"""SBP monetary policy statements and MPC minutes (PDF) -> dataset ``sbp_documents`` (stream ``macro``).

Source: PDFs downloaded by hand in a browser from sbp.org.pk (which blocks
automated requests) into ``data/macro/manual/sbp_mps/<folder>/``. This loader
never makes a network request for them.

Scope (FYP-I): only ``statements_press`` (doc_type ``mps``) and ``minutes``
(doc_type ``mpc_minutes``). Every other folder is counted and logged as "out of
scope for this run"; nothing in it is read. ``MPS-Jan-2015-Eng.pdf`` (a 33-page
report with contents, sections and tables) is skipped and logged as deferred.

Each run:

1. scans the in-scope folders and hashes every PDF (SHA-256). Files with the
   same hash are one document; the ``MPS-`` name is preferred as
   ``source_file`` and the other names go to ``source_file_aliases``;
2. skips a document whose hash, ``EXTRACTOR_VERSION`` and chunk-config hash
   are already in the previous processed file (re-runs do not reprocess
   unchanged files). A file name whose bytes changed is a new document; the
   old version's rows are kept;
3. reads every remaining document with pdfplumber and builds it in memory.
   The run stops, before anything is written, on a document with no
   parseable date or no text;
4. saves the raw PDFs of documents not seen before, unmodified, to
   ``raw/fetch_date=D/<run>_<name>`` (plus a copy of ``_download_log.csv``),
   one row per page to ``interim/fetch_date=D/pages-<run>.parquet``, and the
   chunks to ``processed/chunks.parquet`` (previous rows kept);
5. rebuilds ``processed/decisions.parquet`` (one row per statement) from the
   processed statement text, then compares it read-only with
   ``data/macro/policy_rate/processed/policy_rate.parquet`` and lists every
   date or value mismatch in the run log;
6. writes the run log, uploads this run's files to HF ``macro/sbp_documents/``
   (not with ``--no-upload``) and writes
   ``backend/data_manifests/macro_sbp_documents.json``.

Cleaning (per page): ``dedupe_chars()``; characters whose text matrix shows
rotation are dropped; U+2010 becomes ``-``; U+F0B7 bullet glyphs are removed
(a line that started with one still starts a new paragraph); curly quotes are
kept. Lines that repeat on at least two pages and on more than 30% of pages
are removed, and so are page labels (``Page 2``, or a bare 1-3 digit line).

Dates come from the document text, never from the file name: statements
"Monetary Policy Statement <Month D, YYYY>"; minutes "HELD [AT KARACHI] ON
<WEEKDAY>, <MONTH D[,] YYYY>". ``effective_date`` comes from "with effect
from", "effective from" or "w.e.f." followed by a date.

``published_at``: statements = ``event_date`` 23:59:59 Asia/Karachi in UTC,
basis ``same_day_announcement_inferred`` (inferred from PDF creation
timestamps on the announcement day, unverified); minutes = null, basis
``unknown``.

Run from ``backend/``::

    python -m jobs.macro_sbp_documents --no-upload
    python -m jobs.macro_sbp_documents [--source-url-statements URL] [--source-url-minutes URL]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import logging
import re
import statistics
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from jobs import easydata as ed
from jobs import us_macro as um
from jobs.common import DATA_DIR, REPO_ROOT, git_info, hf_download, upload_to_hf
from jobs.easydata import PKT
from jobs.us_macro import UsMacroError

log = logging.getLogger("jobs.macro_sbp_documents")

STREAM = "macro"
DATASET = "sbp_documents"
HF_PREFIX = "macro/sbp_documents"
LOCAL_ROOT = DATA_DIR / "macro" / "sbp_documents"
MANUAL_ROOT = DATA_DIR / "macro" / "manual" / "sbp_mps"
POLICY_RATE_PATH = DATA_DIR / "macro" / "policy_rate" / "processed" / "policy_rate.parquet"
CHUNKS_REL = "processed/chunks.parquet"
DECISIONS_REL = "processed/decisions.parquet"
SCRIPT = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()

#: Bump whenever cleaning, date parsing or segmentation changes: every
#: document is then reprocessed (and results built on the old text are stale).
EXTRACTOR_VERSION = "1"

#: Chunking parameters. Their hash is stored on every chunk; a change
#: reprocesses every document.
DEFAULT_CHUNK_CONFIG: dict[str, Any] = {
    "max_chars": 2500,  # a paragraph longer than this is split at sentence ends
    "paragraph_gap_ratio": 2.0,  # unnumbered documents: a line gap above ratio x median starts a paragraph
}

DOC_TYPE_MPS = "mps"
DOC_TYPE_MINUTES = "mpc_minutes"
IN_SCOPE = {"statements_press": DOC_TYPE_MPS, "minutes": DOC_TYPE_MINUTES}
SUBTYPES = {DOC_TYPE_MPS: "decision_statement", DOC_TYPE_MINUTES: "minutes"}
DEFERRED = {
    "MPS-Jan-2015-Eng.pdf": (
        "33-page full Monetary Policy Statement report (contents, 7 sections, tables, figures); "
        "needs the long-report path; deferred"
    ),
}
DOWNLOAD_LOG = "_download_log.csv"
ACQ_MANUAL = "manual_download"

BASIS_STATEMENT = "same_day_announcement_inferred"
BASIS_UNKNOWN = "unknown"

REPEAT_PAGE_SHARE = 0.30  # a line on >= 2 pages and on more than this share of pages is a running header/footer
BOLD_SHARE = 0.6  # share of a line's characters in a bold font for it to count as bold
HEADING_MAX_CHARS = 100
LOW_TEXT_CHARS = 50  # a page with less cleaned text than this is flagged
#: pdfplumber groups characters into a line within this vertical distance
#: (default 3). MPC-Meeting-held-on-July-30-2025.pdf draws two headings about
#: 2 pt below the last line of a paragraph; at 3 they merge and interleave.
LINE_Y_TOLERANCE = 1.5
ROTATION_EPS = 1e-3
TARGET_RATE_START = date(2015, 5, 25)  # docs/data-sources.md, macro_policy_rate: policy-rate window
MAX_STATEMENT_GAP_DAYS = 75  # statements further apart than this leave a gap in coverage
RATE_TOLERANCE = 1e-9

U2010 = "‐"
PUA_BULLET = ""
BULLET_GLYPHS = (PUA_BULLET, "•")

LICENCE = (
    "No licence. sbp.org.pk Disclaimer: content is general information with no warranty and may be changed "
    "or removed without notice; it says nothing about copying, storage or automated access. Site footer: "
    "'Copyright (c) 2026 All Rights Reserved'. The privacy page and robots.txt were not read. Not permission."
)
HANDLING = "Private HF dataset, non-commercial academic use, never redistributed."
NOTES = (
    "SBP Monetary Policy Statements (doc_type mps) and MPC minutes (mpc_minutes), PDFs downloaded manually "
    "in a browser (sbp.org.pk blocks automated requests). FYP-I scope: statements_press and minutes only; "
    "other folders counted, not read; MPS-Jan-2015-Eng.pdf deferred. One document per SHA-256 (other file "
    "names as source_file_aliases, MPS- name preferred). Chunks: one per numbered paragraph (blank-line "
    "paragraphs when unnumbered); minutes one per paragraph under its heading; long paragraphs split at "
    "sentence ends (max_chars in chunk_config). Dates from the document text, never the file name. "
    "published_at: statements event_date 23:59:59 PKT in UTC (basis same_day_announcement_inferred, "
    "unverified); minutes null (basis unknown). decisions.parquet: one row per statement, parsed with "
    "documented regexes; unparsed fields flagged, never guessed; compared read-only with macro_policy_rate. "
    "Re-runs skip a hash already processed with the same extractor version and chunk config; a changed file "
    "keeps the old version's rows. " + HANDLING
)

_TS = pa.timestamp("s", tz="UTC")
CHUNK_SCHEMA = pa.schema(
    [
        ("chunk_id", pa.string()),
        ("doc_id", pa.string()),
        ("doc_type", pa.string()),
        ("doc_subtype", pa.string()),
        ("event_date", pa.date32()),
        ("effective_date", pa.date32()),
        ("published_at", _TS),
        ("published_at_basis", pa.string()),
        ("source_file", pa.string()),
        ("source_file_aliases", pa.list_(pa.string())),
        ("file_sha256", pa.string()),
        ("pdf_page", pa.int32()),  # page where the chunk starts, from 1
        ("pdf_page_end", pa.int32()),  # page where it ends
        ("position", pa.int32()),  # order within the document, from 0
        ("section_heading", pa.string()),
        ("text", pa.string()),
        ("extractor_version", pa.string()),
        ("pdfplumber_version", pa.string()),
        ("chunk_config_hash", pa.string()),
        ("raw_file", pa.string()),
        ("run_id", pa.string()),
    ]
)
PAGE_SCHEMA = pa.schema(
    [
        ("file_sha256", pa.string()),
        ("source_file", pa.string()),
        ("pdf_page", pa.int32()),
        ("chars_total", pa.int32()),
        ("chars_dedupe_dropped", pa.int32()),
        ("chars_rotated_dropped", pa.int32()),
        ("u2010_converted", pa.int32()),
        ("bullets_removed", pa.int32()),
        ("raw_text", pa.string()),  # pdfplumber extract_text() before any cleaning
        ("clean_lines", pa.list_(pa.string())),  # after character cleaning, before line removal
        ("removed_lines", pa.list_(pa.string())),  # repeated lines, page labels, title block
        ("low_text", pa.bool_()),
        ("run_id", pa.string()),
    ]
)
DECISION_SCHEMA = pa.schema(
    [
        ("doc_id", pa.string()),
        ("file_sha256", pa.string()),
        ("source_file", pa.string()),
        ("event_date", pa.date32()),
        ("effective_date", pa.date32()),
        ("decision_body", pa.string()),  # mpc, central_board, or null
        ("decision", pa.string()),  # unchanged, increase, decrease, or null when unparsed
        ("rate_after", pa.float64()),
        ("change_bps", pa.int32()),  # signed; 0 for unchanged
        ("rate_before_stated", pa.float64()),  # only when the sentence states it ("from 8.5 percent")
        ("decision_text", pa.string()),  # the matched text, verbatim
        ("parse_status", pa.string()),  # parsed or flagged
        ("parse_flags", pa.list_(pa.string())),
        ("run_id", pa.string()),
    ]
)
PREVIOUS_COLUMNS = ("file_sha256", "extractor_version", "chunk_config_hash", "source_file", "raw_file")


class SbpDocumentsError(RuntimeError):
    """The run must stop."""


def _now() -> datetime:
    """Now in UTC, whole seconds. A function so tests can fix it."""
    return datetime.now(UTC).replace(microsecond=0)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config_hash(config: dict[str, Any]) -> str:
    return _sha256(json.dumps(config, sort_keys=True).encode())[:16]


def pdfplumber_version() -> str:
    import pdfplumber

    return str(pdfplumber.__version__)


# --------------------------------------------------------------------------
# Character and line cleaning
# --------------------------------------------------------------------------


def clean_text(text: str) -> str:
    """U+2010 -> '-', U+F0B7 removed, whitespace runs collapsed. Curly quotes kept."""
    return " ".join(text.replace(U2010, "-").replace(PUA_BULLET, " ").split())


def is_unrotated(obj: dict[str, Any]) -> bool:
    """Keep every non-char object, and chars whose text matrix is unrotated
    (``b`` and ``c`` zero, ``a`` positive). Rotated chart labels and side tabs
    fail this and are dropped."""
    if obj.get("object_type") != "char":
        return True
    matrix = obj.get("matrix")
    if not matrix:
        return True
    a, b, c = matrix[0], matrix[1], matrix[2]
    return a > 0 and abs(b) <= ROTATION_EPS and abs(c) <= ROTATION_EPS


@dataclass(frozen=True)
class Line:
    page: int  # from 1
    text: str  # cleaned
    top: float
    bottom: float
    x0: float
    bold: bool
    bullet: bool  # started with a bullet glyph before cleaning


@dataclass
class PageExtract:
    page: int
    lines: list[Line]
    raw_text: str
    stats: dict[str, int]


def page_lines(page: Any, page_no: int) -> PageExtract:
    """Clean one pdfplumber page (or anything with the same methods)."""
    raw_text = page.extract_text() or ""
    total = len(page.chars)
    deduped = page.dedupe_chars()
    kept = deduped.filter(is_unrotated)
    texts = "".join(str(c.get("text", "")) for c in kept.chars)
    stats = {
        "chars_total": total,
        "chars_dedupe_dropped": total - len(deduped.chars),
        "chars_rotated_dropped": len(deduped.chars) - len(kept.chars),
        "u2010_converted": texts.count(U2010),
        "bullets_removed": texts.count(PUA_BULLET),
    }
    lines: list[Line] = []
    for raw in kept.extract_text_lines(strip=True, return_chars=True, y_tolerance=LINE_Y_TOLERANCE):
        text = str(raw.get("text", ""))
        chars = raw.get("chars") or []
        bold = sum(1 for c in chars if "bold" in str(c.get("fontname", "")).lower())
        cleaned = clean_text(text)
        if not cleaned:
            continue
        lines.append(
            Line(
                page=page_no,
                text=cleaned,
                top=float(raw["top"]),
                bottom=float(raw["bottom"]),
                x0=float(raw["x0"]),
                bold=bool(chars) and bold / len(chars) >= BOLD_SHARE,
                bullet=text.lstrip().startswith(BULLET_GLYPHS),
            )
        )
    return PageExtract(page_no, lines, raw_text, stats)


def read_pdf(data: bytes) -> list[PageExtract]:
    """Every page of a PDF held in memory. The only pdfplumber entry point."""
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [page_lines(p, i + 1) for i, p in enumerate(pdf.pages)]


_PAGE_LABEL_RE = re.compile(r"^(?:Page\s+)?\d{1,3}(?:\s+of\s+\d{1,3})?$", re.IGNORECASE)
#: A short line ending in "Page N" or "Page N of M": a footer whose page number
#: changes on every page, so the repeat rule cannot catch it.
_PAGE_FOOTER_RE = re.compile(r"\bPage\s+\d{1,3}(?:\s+of\s+\d{1,3})?$", re.IGNORECASE)
PAGE_FOOTER_MAX_CHARS = 100


def is_page_label(text: str) -> bool:
    """``2``, ``Page 2``, ``Page 2 of 5``, or a short line ending in one of
    them (``Minutes of the MPC Meeting held on July 30, 2025 Page 4 of 5``)."""
    text = text.strip()
    return bool(_PAGE_LABEL_RE.match(text)) or (len(text) <= PAGE_FOOTER_MAX_CHARS and bool(_PAGE_FOOTER_RE.search(text)))


def repeated_lines(pages: Sequence[Sequence[Line]], share: float = REPEAT_PAGE_SHARE) -> set[str]:
    """Texts on at least two pages and on more than ``share`` of all pages."""
    n = len(pages)
    if n < 2:
        return set()
    counts: Counter[str] = Counter()
    for lines in pages:
        counts.update({ln.text for ln in lines})
    return {t for t, c in counts.items() if c >= 2 and c / n > share}


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTH_ALT = "|".join(_MONTHS)
_MDY = rf"(?P<m1>{_MONTH_ALT})\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+(?P<y1>\d{{4}})"
_DMY = rf"(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m2>{_MONTH_ALT})\s*,?\s+(?P<y2>\d{{4}})"

#: "Monetary Policy Statement January 29, 2024" (title and date may be on two lines).
STATEMENT_DATE_RE = re.compile(rf"\bMonetary\s+Policy\s+Statement\s*,?\s+{_MDY}", re.IGNORECASE)
#: "HELD AT KARACHI ON MONDAY, OCTOBER 26, 2026"; 2024 minutes omit "AT KARACHI",
#: MPC-May-5-2025 omits the comma before the year.
MINUTES_DATE_RE = re.compile(
    rf"\bHELD\s+(?:AT\s+KARACHI\s+)?ON\s+(?P<weekday>{'|'.join(_WEEKDAYS)})\s*,?\s+{_MDY}", re.IGNORECASE
)
#: "with effect from April 28, 2026", "effective from 24th March 2015", "w.e.f. December 16, 2025".
EFFECTIVE_RE = re.compile(
    rf"\b(?P<phrase>with\s+effect\s+from|effective\s+from|w\.e\.f\.?)\s+(?:{_MDY}|{_DMY})", re.IGNORECASE
)


def date_from_match(m: re.Match[str]) -> date:
    groups = m.groupdict()
    if groups.get("m1"):
        month, day, year = groups["m1"], groups["d1"], groups["y1"]
    else:
        month, day, year = groups["m2"], groups["d2"], groups["y2"]
    try:
        return date(int(year), _MONTHS.index(month.capitalize()) + 1, int(day))
    except ValueError:
        raise SbpDocumentsError(f"impossible date {m.group(0)!r}") from None


def find_title_date(lines: Sequence[Line], doc_type: str) -> tuple[int, date, re.Match[str]]:
    """(number of title lines, date, match). The title block is every line up
    to and including the one where the date pattern first completes. Raises
    when there is no match."""
    pattern = STATEMENT_DATE_RE if doc_type == DOC_TYPE_MPS else MINUTES_DATE_RE
    acc = ""
    for i, ln in enumerate(lines):
        acc = f"{acc} {ln.text}".strip()
        m = pattern.search(acc)
        if m:
            return i + 1, date_from_match(m), m
    what = "'Monetary Policy Statement <date>'" if doc_type == DOC_TYPE_MPS else "'HELD ... ON <weekday>, <date>'"
    raise SbpDocumentsError(f"no {what} on page 1")


def find_effective_dates(text: str) -> list[tuple[date, str]]:
    """Every (date, matched text) for the effective-date phrases, in order."""
    return [(date_from_match(m), m.group(0)) for m in EFFECTIVE_RE.finditer(text)]


# --------------------------------------------------------------------------
# Paragraphs and chunks
# --------------------------------------------------------------------------

_NUM_RE = re.compile(r"^(\d{1,2})\.\s+\S")
_SENTENCE_GAP = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(“\"‘])")


def is_heading(ln: Line) -> bool:
    text = ln.text
    return (
        ln.bold
        and not ln.bullet
        and not _NUM_RE.match(text)
        and len(text) <= HEADING_MAX_CHARS
        and not text.endswith((".", ",", ";"))
        and any(ch.isalpha() for ch in text)
    )


def is_numbered(lines: Sequence[Line]) -> bool:
    """True when the body has paragraphs numbered 1. and 2."""
    numbers = [int(m.group(1)) for ln in lines if (m := _NUM_RE.match(ln.text))]
    return 1 in numbers and 2 in numbers[numbers.index(1) :]


@dataclass
class Paragraph:
    heading: str | None
    number: int | None
    lines: list[Line] = field(default_factory=list)


def segment(lines: Sequence[Line], *, gap_ratio: float) -> tuple[list[Paragraph], list[str]]:
    """Paragraphs and notes. Numbered documents break on the next expected
    paragraph number; unnumbered ones on a line gap above ``gap_ratio`` x the
    median gap. Both break on headings (which are not paragraph text) and on
    bulleted lines. A paragraph may continue across a page."""
    numbered = is_numbered(lines)
    gaps = [b.top - a.bottom for a, b in itertools.pairwise(lines) if a.page == b.page and b.top - a.bottom > 0]
    median = statistics.median(gaps) if gaps else 0.0
    notes: list[str] = []
    paragraphs: list[Paragraph] = []
    heading: str | None = None
    current: Paragraph | None = None
    expected = 1
    prev: Line | None = None
    for ln in lines:
        if is_heading(ln):
            if current is not None:
                paragraphs.append(current)
            current, heading, prev = None, ln.text, ln
            continue
        m = _NUM_RE.match(ln.text)
        starts, number = False, None
        if numbered and m and int(m.group(1)) == expected:
            starts, number, expected = True, expected, expected + 1
        elif numbered and m and expected < int(m.group(1)) <= expected + 3:
            # e.g. 9. while 8. was never found: a paragraph number was missed.
            # Other numbers at a line start ("August\n28. This") are ordinary text.
            notes.append(f"p{ln.page}: line starts with '{m.group(1)}.' but paragraph {expected} was expected")
        if ln.bullet:
            starts = True
        if (
            not numbered
            and prev is not None
            and prev.page == ln.page
            and median > 0
            and ln.top - prev.bottom > gap_ratio * median
        ):
            starts = True
        if current is None or starts:
            if current is not None:
                paragraphs.append(current)
            current = Paragraph(heading, number)
        current.lines.append(ln)
        prev = ln
    if current is not None:
        paragraphs.append(current)
    return paragraphs, notes


def join_lines(lines: Sequence[Line]) -> tuple[str, list[tuple[int, int]]]:
    """Paragraph text and (offset, page) where each line starts. A line ending
    in letter + '-' joins the next without a space ("end-" + "June")."""
    text = ""
    starts: list[tuple[int, int]] = []
    for ln in lines:
        if text and not re.search(r"[A-Za-z]-$", text):
            text += " "
        starts.append((len(text), ln.page))
        text += ln.text
    return text, starts


def split_spans(text: str, max_chars: int) -> list[tuple[int, int]]:
    """(start, end) spans of at most ``max_chars``, cut at sentence ends,
    or at a space when one sentence is longer than ``max_chars``."""
    if len(text) <= max_chars:
        return [(0, len(text))]
    cuts = [0, *(m.end() for m in _SENTENCE_GAP.finditer(text)), len(text)]
    spans: list[tuple[int, int]] = []
    start: int | None = None
    end = 0
    for s, e in itertools.pairwise(cuts):
        if e - s > max_chars:
            if start is not None:
                spans.append((start, end))
                start = None
            pos = s
            while e - pos > max_chars:
                cut = text.rfind(" ", pos, pos + max_chars)
                cut = pos + max_chars if cut <= pos else cut
                spans.append((pos, cut))
                pos = cut
            start, end = pos, e
        elif start is None:
            start, end = s, e
        elif e - start <= max_chars:
            end = e
        else:
            spans.append((start, end))
            start, end = s, e
    if start is not None:
        spans.append((start, end))
    out = []
    for s, e in spans:
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e > s:
            out.append((s, e))
    return out


def _page_at(starts: Sequence[tuple[int, int]], offset: int) -> int:
    page = starts[0][1]
    for off, p in starts:
        if off > offset:
            break
        page = p
    return page


@dataclass(frozen=True)
class Chunk:
    position: int
    pdf_page: int
    pdf_page_end: int
    section_heading: str | None
    text: str


def chunk_paragraphs(paragraphs: Sequence[Paragraph], max_chars: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    for para in paragraphs:
        text, starts = join_lines(para.lines)
        for s, e in split_spans(text, max_chars):
            chunks.append(Chunk(len(chunks), _page_at(starts, s), _page_at(starts, e - 1), para.heading, text[s:e]))
    return chunks


def chunk_id(sha: str, page: int, position: int) -> str:
    return f"{sha[:16]}-p{page:03d}-c{position:03d}"


# --------------------------------------------------------------------------
# Documents
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceFile:
    folder: str
    name: str
    path: Path
    sha256: str
    size: int
    modified_at: datetime  # file system time; not a download time


@dataclass
class Group:
    """One document: all in-scope files with the same bytes."""

    sha256: str
    doc_type: str
    source: SourceFile  # the preferred name
    aliases: list[str]


def choose_source(names: Iterable[str]) -> str:
    """The ``MPS-`` name if there is one, else the first name in sort order."""
    names = sorted(names)
    preferred = [n for n in names if n.startswith("MPS-")]
    return (preferred or names)[0]


def group_by_hash(files: Sequence[SourceFile]) -> list[Group]:
    by_sha: dict[str, list[SourceFile]] = {}
    for f in files:
        by_sha.setdefault(f.sha256, []).append(f)
    groups = []
    for sha, members in sorted(by_sha.items(), key=lambda kv: choose_source(m.name for m in kv[1])):
        folders = sorted({m.folder for m in members})
        if len(folders) > 1:
            raise SbpDocumentsError(f"the same file (SHA-256 {sha[:12]}) is in several folders: {folders}")
        name = choose_source(m.name for m in members)
        source = next(m for m in members if m.name == name)
        aliases = sorted(m.name for m in members if m.name != name)
        groups.append(Group(sha, IN_SCOPE[folders[0]], source, aliases))
    return groups


@dataclass
class Document:
    group: Group
    event_date: date
    effective_date: date | None
    chunks: list[Chunk]
    pages: list[PageExtract]
    removed: dict[int, list[str]]
    report: dict[str, Any]
    warnings: list[str]

    @property
    def doc_id(self) -> str:
        return f"{self.group.doc_type}:{self.event_date.isoformat()}"


def build_document(
    group: Group, pages: Sequence[PageExtract], *, chunk_config: dict[str, Any], today: date
) -> Document:
    """Clean lines, find dates, segment and chunk one document. Pure: tests
    pass synthetic pages."""
    name = group.source.name
    if not pages:
        raise SbpDocumentsError(f"{name}: no pages")
    repeated = repeated_lines([p.lines for p in pages])
    title_count, event_date, title_match = find_title_date(pages[0].lines, group.doc_type)
    if event_date > today:
        raise SbpDocumentsError(f"{name}: date {event_date} in the text is after today ({today})")
    if event_date.year < 2000:
        raise SbpDocumentsError(f"{name}: date {event_date} in the text is before 2000")
    warnings: list[str] = []
    weekday = title_match.groupdict().get("weekday")
    if weekday and weekday.capitalize() != _WEEKDAYS[event_date.weekday()]:
        warnings.append(f"{name}: text says {weekday} but {event_date} is a {_WEEKDAYS[event_date.weekday()]}")

    body: list[Line] = []
    removed: dict[int, list[str]] = {}
    for p in pages:
        for i, ln in enumerate(p.lines):
            if (p.page == pages[0].page and i < title_count) or ln.text in repeated or is_page_label(ln.text):
                removed.setdefault(p.page, []).append(ln.text)
            else:
                body.append(ln)
    low_text = [p.page for p in pages if sum(len(ln.text) for ln in p.lines) < LOW_TEXT_CHARS]
    if low_text:
        warnings.append(f"{name}: page(s) {low_text} have under {LOW_TEXT_CHARS} characters of text (possible scan or blank)")

    paragraphs, notes = segment(body, gap_ratio=float(chunk_config["paragraph_gap_ratio"]))
    warnings += [f"{name}: {n}" for n in notes]
    chunks = chunk_paragraphs(paragraphs, int(chunk_config["max_chars"]))
    if not chunks:
        raise SbpDocumentsError(f"{name}: no text after cleaning")

    full_text = "\n".join(c.text for c in chunks)
    effective = find_effective_dates(full_text)
    distinct = sorted({d for d, _ in effective})
    if len(distinct) > 1:
        warnings.append(f"{name}: several effective dates {[d.isoformat() for d in distinct]}; the first is used")
    effective_date = effective[0][0] if effective else None
    if effective_date is not None and effective_date < event_date:
        warnings.append(f"{name}: effective date {effective_date} is before the document date {event_date}")

    report = {
        "doc_id": f"{group.doc_type}:{event_date.isoformat()}",
        "source_file": name,
        "source_file_aliases": group.aliases,
        "file_sha256": group.sha256,
        "pages": len(pages),
        "title_text": title_match.group(0),
        "event_date": event_date.isoformat(),
        "effective_date": None if effective_date is None else effective_date.isoformat(),
        "effective_date_text": [t for _, t in effective],
        "numbered": is_numbered(body),
        "paragraphs": len(paragraphs),
        "chunks": len(chunks),
        "headings": sorted({p.heading for p in paragraphs if p.heading}),
        "repeated_lines_removed": sorted(repeated),
        "low_text_pages": low_text,
        "chars_dedupe_dropped": sum(p.stats.get("chars_dedupe_dropped", 0) for p in pages),
        "chars_rotated_dropped": sum(p.stats.get("chars_rotated_dropped", 0) for p in pages),
        "u2010_converted": sum(p.stats.get("u2010_converted", 0) for p in pages),
        "bullets_removed": sum(p.stats.get("bullets_removed", 0) for p in pages),
    }
    return Document(group, event_date, effective_date, chunks, list(pages), removed, report, warnings)


def chunk_rows(
    doc: Document, *, raw_file: str, run_id: str, cfg_hash: str, plumber_version: str
) -> list[dict[str, Any]]:
    g = doc.group
    if g.doc_type == DOC_TYPE_MPS:
        published_at: datetime | None = um.end_of_day_pkt(doc.event_date)
        basis = BASIS_STATEMENT
    else:
        published_at, basis = None, BASIS_UNKNOWN
    return [
        {
            "chunk_id": chunk_id(g.sha256, c.pdf_page, c.position),
            "doc_id": doc.doc_id,
            "doc_type": g.doc_type,
            "doc_subtype": SUBTYPES[g.doc_type],
            "event_date": doc.event_date,
            "effective_date": doc.effective_date,
            "published_at": published_at,
            "published_at_basis": basis,
            "source_file": g.source.name,
            "source_file_aliases": list(g.aliases),
            "file_sha256": g.sha256,
            "pdf_page": c.pdf_page,
            "pdf_page_end": c.pdf_page_end,
            "position": c.position,
            "section_heading": c.section_heading,
            "text": c.text,
            "extractor_version": EXTRACTOR_VERSION,
            "pdfplumber_version": plumber_version,
            "chunk_config_hash": cfg_hash,
            "raw_file": raw_file,
            "run_id": run_id,
        }
        for c in doc.chunks
    ]


def page_rows(doc: Document, run_id: str) -> list[dict[str, Any]]:
    return [
        {
            "file_sha256": doc.group.sha256,
            "source_file": doc.group.source.name,
            "pdf_page": p.page,
            **{k: p.stats.get(k, 0) for k in ("chars_total", "chars_dedupe_dropped", "chars_rotated_dropped", "u2010_converted", "bullets_removed")},
            "raw_text": p.raw_text,
            "clean_lines": [ln.text for ln in p.lines],
            "removed_lines": doc.removed.get(p.page, []),
            "low_text": p.page in doc.report["low_text_pages"],
            "run_id": run_id,
        }
        for p in doc.pages
    ]


# --------------------------------------------------------------------------
# Decisions
# --------------------------------------------------------------------------

_RATE = r"(?P<{name}>\d{{1,2}}(?:\.\d{{1,2}})?)\s*(?:percent|per\s+cent|%)"
#: "decided to" opens the decision; the verb phrase must follow it directly.
DECIDED_RE = re.compile(r"\bdecided\s+to\s+", re.IGNORECASE)
#: keep / leave / maintain the [SBP] policy rate [unchanged] at <rate>.
UNCHANGED_RE = re.compile(
    r"(?P<verb>keep|leave|maintain)\s+the\s+(?:SBP\s+)?policy\s+rate\s+(?:unchanged\s+)?at\s+" + _RATE.format(name="rate"),
    re.IGNORECASE,
)
#: increase / raise / hike / cut / reduce / decrease / lower the [SBP] policy rate
#: by <n> bps|basis points [from <rate>] [to <rate>].
CHANGE_RE = re.compile(
    r"(?P<verb>increase|raise|hike|cut|reduce|decrease|lower)\s+the\s+(?:SBP\s+)?policy\s+rate\s+by\s+"
    r"(?P<bps>\d{1,4})\s*(?:bps|basis\s+points)"
    r"(?:\s+from\s+" + _RATE.format(name="before") + r")?"
    r"(?:\s+to\s+" + _RATE.format(name="rate") + r")?",
    re.IGNORECASE,
)
_UP = {"increase", "raise", "hike"}


@dataclass(frozen=True)
class Decision:
    decision: str | None
    rate_after: float | None
    change_bps: int | None
    rate_before_stated: float | None
    decision_body: str | None
    decision_text: str | None
    flags: tuple[str, ...]

    @property
    def parse_status(self) -> str:
        return "flagged" if self.flags else "parsed"


def parse_decision(text: str) -> Decision:
    """The policy-rate decision in a statement. Fields the text does not
    state are left null and flagged; nothing is inferred."""
    text = " ".join(text.split())
    found: list[tuple[re.Match[str], re.Match[str], str]] = []
    for d in DECIDED_RE.finditer(text):
        for kind, rx in (("unchanged", UNCHANGED_RE), ("change", CHANGE_RE)):
            m = rx.match(text, d.end())
            if m:
                found.append((d, m, kind))
                break
    if not found:
        return Decision(None, None, None, None, None, None, ("no_decision_sentence",))
    flags: list[str] = []
    decided, m, kind = found[0]
    if len({(k, mm.group(0).lower()) for _, mm, k in found}) > 1:
        flags.append("multiple_decision_sentences")
    before_text = text[max(0, decided.start() - 120) : decided.start()]
    if "central board" in before_text.lower():
        body: str | None = "central_board"
    elif re.search(r"\b(?:MPC|Committee)\b", before_text):
        body = "mpc"
    else:
        body = None
        flags.append("decision_body_not_found")
    rate = m.group("rate")
    rate_after = None if rate is None else float(rate)
    if kind == "unchanged":
        return Decision("unchanged", rate_after, 0, None, body, m.group(0), tuple(flags))
    up = m.group("verb").lower() in _UP
    bps = int(m.group("bps")) * (1 if up else -1)
    before = m.group("before")
    rate_before = None if before is None else float(before)
    if rate_after is None:
        flags.append("rate_after_not_stated")
    if rate_before is not None and rate_after is not None and round((rate_after - rate_before) * 100) != bps:
        flags.append("stated_rates_disagree_with_bps")
    return Decision("increase" if up else "decrease", rate_after, bps, rate_before, body, m.group(0), tuple(flags))


def decision_rows(chunks: Sequence[dict[str, Any]], run_id: str) -> list[dict[str, Any]]:
    """One row per statement, parsed from its processed chunk text in order."""
    by_sha: dict[str, list[dict[str, Any]]] = {}
    for r in chunks:
        if r["doc_type"] == DOC_TYPE_MPS:
            by_sha.setdefault(r["file_sha256"], []).append(r)
    rows = []
    for members in by_sha.values():
        members.sort(key=lambda r: r["position"])
        first = members[0]
        d = parse_decision(" ".join(r["text"] for r in members))
        rows.append(
            {
                "doc_id": first["doc_id"],
                "file_sha256": first["file_sha256"],
                "source_file": first["source_file"],
                "event_date": first["event_date"],
                "effective_date": first["effective_date"],
                "decision_body": d.decision_body,
                "decision": d.decision,
                "rate_after": d.rate_after,
                "change_bps": d.change_bps,
                "rate_before_stated": d.rate_before_stated,
                "decision_text": d.decision_text,
                "parse_status": d.parse_status,
                "parse_flags": list(d.flags),
                "run_id": run_id,
            }
        )
    rows.sort(key=lambda r: (r["event_date"], r["doc_id"], r["file_sha256"]))
    return rows


# --------------------------------------------------------------------------
# Read-only comparison with macro_policy_rate
# --------------------------------------------------------------------------


@dataclass
class RateSeries:
    """The policy rate as macro_policy_rate defines it: the reverse repo
    before ``TARGET_RATE_START``, the target rate from it."""

    reverse_repo: list[tuple[date, float]]
    target: list[tuple[date, float]]

    @classmethod
    def from_rows(cls, rows: Iterable[dict[str, Any]]) -> RateSeries:
        rows = list(rows)

        def pick(role: str) -> list[tuple[date, float]]:
            return sorted((r["observation_date"], float(r["value"])) for r in rows if r["series_role"] == role)

        return cls(pick("reverse_repo_ceiling"), pick("policy_target"))

    def _series(self, d: date) -> list[tuple[date, float]]:
        return self.reverse_repo if d < TARGET_RATE_START else self.target

    def on(self, d: date) -> tuple[date, float] | None:
        """(row date, value) in effect on ``d``."""
        last = None
        for obs, value in self._series(d):
            if obs > d:
                break
            last = (obs, value)
        return last

    def change_dates(self) -> list[tuple[date, float, float]]:
        """(date, value before, value after) where the policy rate changes."""
        out = []
        prev: float | None = None
        for obs, value in [*(r for r in self.reverse_repo if r[0] < TARGET_RATE_START), *self.target]:
            if prev is not None and abs(value - prev) > RATE_TOLERANCE:
                out.append((obs, prev, value))
            prev = value
        return out


def compare_with_policy_rate(decisions: Sequence[dict[str, Any]], series: RateSeries) -> dict[str, Any]:
    """Every date or value mismatch between the statements and the series,
    plus series changes inside statement coverage that no statement explains."""
    mismatches: list[dict[str, Any]] = []
    not_compared: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    compared = 0
    explained: set[date] = set()
    changes = series.change_dates()

    def add(row: dict[str, Any], kind: str, detail: str, statement: Any, in_series: Any) -> None:
        mismatches.append(
            {
                "doc_id": row["doc_id"],
                "source_file": row["source_file"],
                "kind": kind,
                "statement": statement,
                "series": in_series,
                "detail": detail,
            }
        )

    for row in decisions:
        ev: date = row["event_date"]
        if row["decision"] is None:
            not_compared.append({"doc_id": row["doc_id"], "reason": "decision not parsed", "flags": row["parse_flags"]})
            continue
        if series.on(ev - timedelta(days=1)) is None:
            not_compared.append({"doc_id": row["doc_id"], "reason": "before the series starts"})
            continue
        compared += 1
        near = [(c, b, a) for c, b, a in changes if ev - timedelta(days=3) <= c <= ev + timedelta(days=7)]
        near_text = [f"{c} ({b:g} -> {a:g})" for c, b, a in near]
        before = series.on(ev - timedelta(days=1))
        assert before is not None
        if row["decision"] == "unchanged":
            after = series.on(ev + timedelta(days=1))
            assert after is not None
            if abs(after[1] - row["rate_after"]) > RATE_TOLERANCE or abs(before[1] - row["rate_after"]) > RATE_TOLERANCE:
                add(row, "value", "statement says unchanged at this rate", row["rate_after"], f"{before[1]:g} before {ev}, {after[1]:g} on {ev + timedelta(days=1)}")
            if near:
                add(row, "date", "statement says unchanged but the series changes near the meeting", "unchanged", near_text)
            continue
        eff: date | None = row["effective_date"]
        expected = eff if eff is not None else ev + timedelta(days=1)
        if eff is None:
            notes.append({"doc_id": row["doc_id"], "note": f"no effective date stated; dates not compared, values compared on {expected} (event date + 1 day)"})
        if any(c == expected for c, _, _ in near):
            explained.add(expected)
        else:
            if eff is not None:
                add(row, "date", "no series change on the stated effective date", eff.isoformat(), near_text or "no change within -3/+7 days")
            explained.update(c for c, _, _ in near)  # reported here, not again as unexplained
        after = series.on(expected)
        assert after is not None
        if row["rate_after"] is not None and abs(after[1] - row["rate_after"]) > RATE_TOLERANCE:
            add(row, "value", f"rate after the decision, series value on {expected}", row["rate_after"], after[1])
        series_bps = round((after[1] - before[1]) * 100)
        if series_bps != row["change_bps"]:
            add(row, "value", f"change in bps, series {before[1]:g} (day before {ev}) -> {after[1]:g} ({expected})", row["change_bps"], series_bps)

    # Series changes inside covered spans that no statement explains.
    events = sorted({r["event_date"] for r in decisions})
    spans = [(a, b) for a, b in itertools.pairwise(events) if (b - a).days <= MAX_STATEMENT_GAP_DAYS]
    unexplained = []
    for c, b, a in changes:
        if c in explained:
            continue
        if any(s <= c <= e + timedelta(days=7) for s, e in spans):
            unexplained.append({"date": c.isoformat(), "from": b, "to": a})
    return {
        "compared": compared,
        "mismatches": mismatches,
        "not_compared": not_compared,
        "notes": notes,
        "unexplained_series_changes": unexplained,
        "covered_spans": [[s.isoformat(), e.isoformat()] for s, e in _merge_spans(spans)],
    }


def _merge_spans(spans: Sequence[tuple[date, date]]) -> list[tuple[date, date]]:
    out: list[tuple[date, date]] = []
    for s, e in spans:
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def load_policy_rate(path: Path) -> RateSeries | None:
    """The processed macro_policy_rate file, read-only, or ``None`` if absent."""
    if not path.is_file():
        return None
    table = pq.read_table(path, columns=["series_role", "observation_date", "value"])
    return RateSeries.from_rows(table.to_pylist())


# --------------------------------------------------------------------------
# Files, previous run, re-run plan
# --------------------------------------------------------------------------


@dataclass
class Scan:
    files: list[SourceFile]
    out_of_scope: dict[str, int]
    deferred: list[dict[str, Any]]
    other_files: list[str]


def scan_folders(root: Path) -> Scan:
    if not root.is_dir():
        raise SbpDocumentsError(f"manual folder {root} does not exist")
    files: list[SourceFile] = []
    out_of_scope: dict[str, int] = {}
    deferred: list[dict[str, Any]] = []
    other: list[str] = []
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        entries = sorted(f for f in sub.iterdir() if f.is_file())
        pdfs = [f for f in entries if f.suffix.lower() == ".pdf"]
        if sub.name not in IN_SCOPE:
            out_of_scope[sub.name] = len(pdfs)
            continue
        other += [f"{sub.name}/{f.name}" for f in entries if f.suffix.lower() != ".pdf"]
        for f in pdfs:
            data = f.read_bytes()
            st = f.stat()
            if f.name in DEFERRED:
                deferred.append({"file": f"{sub.name}/{f.name}", "sha256": _sha256(data), "reason": DEFERRED[f.name]})
                continue
            modified = datetime.fromtimestamp(st.st_mtime, UTC).replace(microsecond=0)
            files.append(SourceFile(sub.name, f.name, f, _sha256(data), len(data), modified))
    missing = [name for name in IN_SCOPE if not (root / name).is_dir()]
    if missing:
        raise SbpDocumentsError(f"in-scope folder(s) missing under {root}: {missing}")
    return Scan(files, out_of_scope, deferred, other)


def load_previous(*, upload: bool) -> pa.Table | None:
    """The previous processed chunks (HF when uploading, else local), or
    ``None``. A failure to read an existing file stops the run: re-run
    skipping and kept versions depend on it."""
    try:
        if upload:
            remote = hf_download(f"{HF_PREFIX}/{CHUNKS_REL}")
            table = None if remote is None else pq.read_table(remote)
        else:
            local = LOCAL_ROOT / CHUNKS_REL
            table = pq.read_table(local) if local.is_file() else None
    except Exception as exc:  # noqa: BLE001 - reported and the run stops
        raise SbpDocumentsError(f"could not load the previous processed file ({type(exc).__name__}: {exc})") from None
    if table is not None:
        missing = [c for c in PREVIOUS_COLUMNS if c not in table.column_names]
        if missing:
            raise SbpDocumentsError(f"previous processed file lacks columns {missing}")
    return table


@dataclass
class Plan:
    process: list[Group]
    skip: list[Group]
    kept_rows: list[dict[str, Any]]  # previous rows that stay
    replaced: list[str]  # hashes whose older-version rows are replaced
    off_disk: list[str]  # hashes in the previous file but not on disk (rows kept)
    new_versions: list[dict[str, str]]  # a file name whose bytes changed (old rows kept)
    raw_files: dict[str, str]  # sha -> raw file already saved by an earlier run


def plan_run(groups: Sequence[Group], previous: Sequence[dict[str, Any]], *, extractor_version: str, cfg_hash: str) -> Plan:
    prev_keys: dict[str, set[tuple[str, str]]] = {}
    raw_files: dict[str, str] = {}
    names_to_sha: dict[str, set[str]] = {}
    for r in previous:
        prev_keys.setdefault(r["file_sha256"], set()).add((r["extractor_version"], r["chunk_config_hash"]))
        raw_files.setdefault(r["file_sha256"], r["raw_file"])
        for n in [r["source_file"], *(r.get("source_file_aliases") or [])]:
            names_to_sha.setdefault(n, set()).add(r["file_sha256"])
    process = [g for g in groups if (extractor_version, cfg_hash) not in prev_keys.get(g.sha256, set())]
    skip = [g for g in groups if g not in process]
    process_shas = {g.sha256 for g in process}
    on_disk = {g.sha256: g for g in groups}
    kept: list[dict[str, Any]] = []
    for r in previous:
        if r["file_sha256"] in process_shas:
            continue  # replaced by this run's rows
        r = dict(r)
        g = on_disk.get(r["file_sha256"])
        if g is not None:  # names follow the folder as it is now
            r["source_file"], r["source_file_aliases"] = g.source.name, list(g.aliases)
        kept.append(r)
    new_versions = []
    for g in groups:
        for n in [g.source.name, *g.aliases]:
            for old in sorted(names_to_sha.get(n, set()) - {g.sha256}):
                new_versions.append({"file": n, "old_sha256": old, "new_sha256": g.sha256})
    return Plan(
        process=process,
        skip=skip,
        kept_rows=kept,
        replaced=sorted(process_shas & prev_keys.keys()),
        off_disk=sorted(prev_keys.keys() - on_disk.keys()),
        new_versions=new_versions,
        raw_files={s: f for s, f in raw_files.items() if s in on_disk},
    )


def read_download_log(root: Path) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    path = root / DOWNLOAD_LOG
    if not path.is_file():
        return {"file": None, "rows": 0}, {}
    data = path.read_bytes()
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    by_name = {r.get("file_name", ""): r for r in rows if r.get("file_name")}
    return {"file": DOWNLOAD_LOG, "sha256": _sha256(data), "rows": len(rows)}, by_name


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


def run(
    *,
    upload: bool,
    source_url_statements: str | None = None,
    source_url_minutes: str | None = None,
    chunk_config: dict[str, Any] | None = None,
) -> int:
    try:
        return _run(
            upload=upload,
            source_urls={"statements_press": source_url_statements, "minutes": source_url_minutes},
            chunk_config=dict(chunk_config or DEFAULT_CHUNK_CONFIG),
        )
    except (SbpDocumentsError, UsMacroError, ed.EasyDataError) as exc:
        log.error("%s", exc)
        return 1


def _run(*, upload: bool, source_urls: dict[str, str | None], chunk_config: dict[str, Any]) -> int:
    run_at = _now()
    run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
    fetch_date = run_at.date().isoformat()
    today = run_at.astimezone(PKT).date()
    warnings: list[str] = []
    cfg_hash = config_hash(chunk_config)
    plumber = pdfplumber_version()

    # 1. Scan and group.
    scan = scan_folders(MANUAL_ROOT)
    for folder, n in scan.out_of_scope.items():
        log.info("out of scope for this run: %s (%d PDF(s)), not read", folder, n)
    for d in scan.deferred:
        log.info("deferred: %s (%s)", d["file"], d["reason"])
    um.warn_list(warnings, "non-PDF file(s) in in-scope folders (ignored)", scan.other_files)
    groups = group_by_hash(scan.files)
    duplicates = [{"source_file": g.source.name, "aliases": g.aliases, "sha256": g.sha256} for g in groups if g.aliases]
    download_log, log_rows = read_download_log(MANUAL_ROOT)
    no_log_row = [f"{f.folder}/{f.name}" for f in scan.files if f.name not in log_rows]
    if no_log_row:
        warnings.append(
            f"{len(no_log_row)} of {len(scan.files)} file(s) have no row in {DOWNLOAD_LOG} "
            f"({download_log['rows']} row(s)); source URL and download date unknown for them"
        )

    # 2. Re-run plan.
    previous = load_previous(upload=upload)
    prev_rows = [] if previous is None else previous.to_pylist()
    plan = plan_run(groups, prev_rows, extractor_version=EXTRACTOR_VERSION, cfg_hash=cfg_hash)
    for nv in plan.new_versions:
        warnings.append(f"new version of {nv['file']}: SHA-256 {nv['old_sha256'][:12]} -> {nv['new_sha256'][:12]}; old rows kept")
    if plan.replaced:
        warnings.append(f"{len(plan.replaced)} document(s) reprocessed for a new extractor version or chunk config; their older rows replaced")
    um.warn_list(warnings, "hash(es) in the previous processed file not on disk (rows kept)", [s[:12] for s in plan.off_disk])
    log.info("%d document(s) from %d file(s): %d to process, %d unchanged (skipped)", len(groups), len(scan.files), len(plan.process), len(plan.skip))

    # 3. Build every document in memory; any failure stops the run before writing.
    docs: list[Document] = []
    data_by_sha: dict[str, bytes] = {}
    for g in plan.process:
        data = g.source.path.read_bytes()
        if _sha256(data) != g.sha256:
            raise SbpDocumentsError(f"{g.source.name} changed while the run was reading it")
        data_by_sha[g.sha256] = data
        try:
            doc = build_document(g, read_pdf(data), chunk_config=chunk_config, today=today)
        except SbpDocumentsError as exc:
            raise SbpDocumentsError(f"{g.source.folder}/{g.source.name}: {exc}") from None
        docs.append(doc)
        warnings += doc.warnings

    # 4. Raw (documents not seen before), interim, processed.
    raw_dir = LOCAL_ROOT / "raw" / f"fetch_date={fetch_date}"
    run_files: list[Path] = []
    raw_rel: dict[str, str] = dict(plan.raw_files)
    for doc in docs:
        sha = doc.group.sha256
        if sha not in raw_rel:
            path = ed.write_new(raw_dir / f"{run_id}_{doc.group.source.name}", data_by_sha[sha])
            run_files.append(path)
            raw_rel[sha] = path.relative_to(LOCAL_ROOT).as_posix()
    if docs and download_log.get("file"):
        run_files.append(ed.write_new(raw_dir / f"{run_id}_{DOWNLOAD_LOG}", (MANUAL_ROOT / DOWNLOAD_LOG).read_bytes()))
    if docs:
        pages = [r for doc in docs for r in page_rows(doc, run_id)]
        run_files.append(
            ed.write_table(
                pa.Table.from_pylist(pages, schema=PAGE_SCHEMA),
                LOCAL_ROOT / "interim" / f"fetch_date={fetch_date}" / f"pages-{run_id}.parquet",
            )
        )
    new_rows = [r for doc in docs for r in chunk_rows(doc, raw_file=raw_rel[doc.group.sha256], run_id=run_id, cfg_hash=cfg_hash, plumber_version=plumber)]
    chunks = sorted([*plan.kept_rows, *new_rows], key=lambda r: (r["doc_type"], r["event_date"], r["file_sha256"], r["position"]))
    if not chunks:
        raise SbpDocumentsError("no chunks: nothing processed and no previous rows")
    ids = Counter(r["chunk_id"] for r in chunks)
    dup_ids = sorted(k for k, n in ids.items() if n > 1)
    if dup_ids:
        raise SbpDocumentsError(f"duplicate chunk_id(s): {dup_ids[:5]}")
    on_disk = {g.sha256 for g in groups}
    shas_per_doc: dict[str, set[str]] = {}
    for r in chunks:
        if r["file_sha256"] in on_disk:
            shas_per_doc.setdefault(r["doc_id"], set()).add(r["file_sha256"])
    um.warn_list(warnings, "doc_id(s) shared by different files on disk", sorted(k for k, v in shas_per_doc.items() if len(v) > 1))
    run_files.append(ed.write_table(pa.Table.from_pylist(chunks, schema=CHUNK_SCHEMA), LOCAL_ROOT / CHUNKS_REL))

    # 5. Decisions and the read-only policy-rate comparison.
    decisions = decision_rows(chunks, run_id)
    run_files.append(ed.write_table(pa.Table.from_pylist(decisions, schema=DECISION_SCHEMA), LOCAL_ROOT / DECISIONS_REL))
    flagged = [f"{d['doc_id']} {d['parse_flags']}" for d in decisions if d["parse_flags"]]
    um.warn_list(warnings, "statement decision(s) flagged (fields left null, not guessed)", flagged)
    series = load_policy_rate(POLICY_RATE_PATH)
    if series is None:
        comparison: dict[str, Any] = {"status": "skipped", "reason": f"{POLICY_RATE_PATH.relative_to(DATA_DIR).as_posix()} not found"}
        warnings.append("policy-rate comparison skipped: processed macro_policy_rate file not found")
    else:
        comparison = {
            "status": "done",
            "series_file": POLICY_RATE_PATH.relative_to(DATA_DIR).as_posix(),
            "series_sha256": _sha256(POLICY_RATE_PATH.read_bytes()),
            **compare_with_policy_rate(decisions, series),
        }
        for m in comparison["mismatches"]:
            warnings.append(f"policy-rate {m['kind']} mismatch {m['doc_id']}: {m['detail']}: statement {m['statement']}, series {m['series']}")
        for u in comparison["unexplained_series_changes"]:
            warnings.append(f"policy-rate change on {u['date']} ({u['from']:g} -> {u['to']:g}) inside statement coverage matches no statement")

    # 6. Run log.
    doc_reports = [d.report for d in docs]
    by_type = Counter(r["doc_type"] for r in chunks)
    docs_by_type = Counter((r["doc_type"], r["file_sha256"]) for r in chunks)
    event_dates = [r["event_date"] for r in chunks]
    provenance = {
        "acquisition_method": ACQ_MANUAL,
        "source_url_statements": source_urls["statements_press"],
        "source_url_minutes": source_urls["minutes"],
        "download_log": download_log,
        "files": [
            {
                "file": f"{f.folder}/{f.name}",
                "sha256": f.sha256,
                "bytes": f.size,
                "file_modified_at": f.modified_at.isoformat().replace("+00:00", "Z"),
                "download_log_row": log_rows.get(f.name),
            }
            for f in scan.files
        ],
    }
    scope = {
        "in_scope": {name: sum(1 for f in scan.files if f.folder == name) for name in IN_SCOPE},
        "out_of_scope_for_this_run": scan.out_of_scope,
        "deferred": scan.deferred,
    }
    summary: dict[str, Any] = {
        "run_id": run_id,
        "run_at": run_at.isoformat().replace("+00:00", "Z"),
        "git": git_info(),
        "extractor_version": EXTRACTOR_VERSION,
        "pdfplumber_version": plumber,
        "chunk_config": chunk_config,
        "chunk_config_hash": cfg_hash,
        "scope": scope,
        "documents": {
            "files": len(scan.files),
            "unique": len(groups),
            "processed": [g.source.name for g in plan.process],
            "skipped_unchanged": [g.source.name for g in plan.skip],
            "replaced_older_version": plan.replaced,
            "off_disk_kept": plan.off_disk,
            "new_versions": plan.new_versions,
            "duplicates": duplicates,
        },
        "rows": {"chunks": len(chunks), "chunks_by_doc_type": dict(by_type), "documents_by_doc_type": dict(Counter(t for t, _ in docs_by_type)), "decisions": len(decisions)},
        "document_reports": doc_reports,
        "decisions": [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in d.items() if k not in ("run_id", "file_sha256")} for d in decisions],
        "policy_rate_comparison": comparison,
        "provenance": provenance,
        "published_at_basis": {DOC_TYPE_MPS: BASIS_STATEMENT, DOC_TYPE_MINUTES: BASIS_UNKNOWN},
        "licence": LICENCE,
        "handling": HANDLING,
        "warnings": warnings,
    }
    run_files.append(
        ed.write_new(
            LOCAL_ROOT / "runs" / f"fetch_date={fetch_date}" / f"run-{run_id}.json",
            (json.dumps(summary, indent=2, default=str, ensure_ascii=False) + "\n").encode(),
        )
    )
    for w in warnings:
        log.warning("%s", w)

    # 7. Upload, manifest.
    exit_code = ed.finish_run(
        key="",
        upload=upload,
        stream=STREAM,
        dataset=DATASET,
        local_root=LOCAL_ROOT,
        hf_prefix=HF_PREFIX,
        run_id=run_id,
        run_files=run_files,
        source="State Bank of Pakistan Monetary Policy Statements and MPC minutes (PDF), downloaded manually from sbp.org.pk",
        row_count=len(chunks),
        date_range=(min(event_dates), max(event_dates)),
        notes=NOTES,
        extra={
            **provenance,
            "files": None,  # per-file list is in the run log
            "scope": scope,
            "extractor_version": EXTRACTOR_VERSION,
            "pdfplumber_version": plumber,
            "chunk_config": chunk_config,
            "chunk_config_hash": cfg_hash,
            "published_at_basis": {DOC_TYPE_MPS: BASIS_STATEMENT, DOC_TYPE_MINUTES: BASIS_UNKNOWN},
            "rows": summary["rows"],
            "documents": {k: v for k, v in summary["documents"].items() if k not in ("processed", "skipped_unchanged")},
            "policy_rate_comparison": {
                k: (len(v) if isinstance(v, list) and k != "covered_spans" else v) for k, v in comparison.items()
            },
            "licence": LICENCE,
            "handling": HANDLING,
        },
        warnings=warnings,
        script=SCRIPT,
        uploader=upload_to_hf,
        job_log=log,
    )
    log.info(
        "%d chunk(s) from %d document(s), %d decision row(s); %d warning(s); exit code %d",
        len(chunks), len(docs_by_type), len(decisions), len(warnings), exit_code,
    )  # fmt: skip
    return exit_code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--no-upload", action="store_true", help="stage under data/macro/sbp_documents/ only; no HF_TOKEN needed")
    parser.add_argument("--source-url-statements", help="page the statements were downloaded from (recorded verbatim)")
    parser.add_argument("--source-url-minutes", help="page the minutes were downloaded from (recorded verbatim)")
    parser.add_argument("--max-chunk-chars", type=int, default=DEFAULT_CHUNK_CONFIG["max_chars"], help="chunk size limit (config value)")
    args = parser.parse_args(argv)
    if args.max_chunk_chars < 200:
        parser.error("--max-chunk-chars must be at least 200")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run(
        upload=not args.no_upload,
        source_url_statements=args.source_url_statements,
        source_url_minutes=args.source_url_minutes,
        chunk_config={**DEFAULT_CHUNK_CONFIG, "max_chars": args.max_chunk_chars},
    )


if __name__ == "__main__":
    sys.exit(main())
