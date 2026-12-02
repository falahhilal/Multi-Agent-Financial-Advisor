"""World Bank Pink Sheet monthly Brent crude oil price -> dataset ``brent`` (stream ``macro``).

Source: World Bank Commodity Price Data (The Pink Sheet), the monthly
historical workbook ``CMO-Historical-Data-Monthly.xlsx``, linked as "Monthly
prices" from https://www.worldbank.org/en/research/commodity-markets and served
from thedocs.worldbank.org. Only the Brent column (``Monthly Prices`` column C)
is parsed; the raw snapshot is the whole workbook exactly as received.

Two ways to get the workbook:

* fetched (default): the commodity markets page is fetched through
  ``common.http_get`` (robots.txt, project User-Agent, spacing, retries) with
  default TLS verification; the one link to the workbook is found on it and
  the workbook is fetched the same way. If a request fails TLS certificate
  verification the run stops with a message naming the host and the manual
  fallback. Verification is never turned off.
* manual download (fallback): ``--xlsx-file PATH --source-url URL
  --downloaded-at ISO8601``. No page and no network request; the source URL
  must be ``https://thedocs.worldbank.org/.../CMO-Historical-Data-Monthly.xlsx``.

``acquisition_method`` (``fetched`` or ``manual_download``), the workbook's
SHA-256 and size are recorded in the processed rows, the run log and the
manifest.

Each run:

1. fetched mode: fetches the page and stops, before anything is written,
   unless exactly one distinct link ends in ``/CMO-Historical-Data-Monthly.xlsx``
   and it is https on thedocs.worldbank.org; then fetches the workbook;
2. saves the page (fetched mode) and the workbook unmodified to
   ``raw/fetch_date=D/<run>_...``;
3. opens the workbook in memory with the standard library (no extraction to
   disk; size caps on the file and on each part read; only parts named by the
   workbook relationships are read; targets with ``..``, a leading ``/`` or a
   backslash are refused; every XML part is refused if it has a DTD); checks
   ``Monthly Prices`` C5 = ``Crude oil, Brent``, C6 = ``($/bbl)`` and parses
   A4 (``Updated on <Month> <D>, <YYYY>``);
4. writes every data row as read (period text, cell type, value text) to
   ``interim/fetch_date=D/observations-<run>.parquet``;
5. validates and writes ``processed/brent.parquet`` (months marked ``..`` or
   ``…`` are left out and listed):

   * fails on: a header mismatch (C5, C6), an unparseable A4 or one later
     than the retrieval date + 1 day, a period that is not ``YYYYMmm``, a
     duplicate or missing month, a latest month at or after the A4 month, a
     blank, error or text value other than the not-available markers, a value
     <= 0, fewer than ``MIN_DATA_ROWS`` rows, not exactly one Description row
     for Brent;
   * warns on: not-available months, a first month other than 1960M01, a
     latest month earlier than the month before A4, an A4 date more than
     ``MAX_UPDATE_AGE_DAYS`` before retrieval or after the 10th of the month
     after the latest month, values outside 1 to 200, month-on-month log moves
     above 0.5 other than the reviewed 1974M01 and 2020M03, changed A1/A2
     wording, ``Monthly Indices!A4`` or ``Description`` "Updated as of"
     disagreeing with A4, ``Description`` B/T text for Brent different from
     the reviewed text (the attribution needs a re-check), a formula in C, an
     unexpected Content-Type or final host (fetched mode);

6. compares with the previous processed file (revisions above 1e-6 only,
   so float noise is not a revision): full lists to the run log, one summary
   warning line, plus warnings for values that moved while A4 did not change,
   A4 going back, and a different workbook with the same A4 date;
7. writes a run log, uploads this run's files to HF ``macro/brent/`` in one
   commit, then writes ``backend/data_manifests/macro_brent.json`` and uploads
   a copy.

``published_at``: for month M, the 10th of M+1 at 23:59:59 Asia/Karachi,
stored in UTC (basis ``pinksheet_m_plus_1_day10``). The release dates seen
(2025-03-04, 2025-12-02, 2026-05-04, 2026-11-03) are the second US business
day of the month, which is never later than the 5th; the 10th leaves margin.
A month first seen in a run after the dataset's first run has a second bound:
the A4 date of that run + 1 day at 23:59:59 PKT; the later of the two is used
(basis ``pinksheet_updated_on_plus_1d`` when it wins). First-seen fields are
carried over from the previous processed file, so that file must load: a
failure to read it stops the run. Only the latest vintage is served; each
run's raw workbook is the only vintage kept.

Run from ``backend/``::

    python -m jobs.macro_brent              # fetch + upload (needs HF_TOKEN)
    python -m jobs.macro_brent --no-upload  # local only: stage under data/macro/brent/
    python -m jobs.macro_brent --xlsx-file PATH --source-url URL --downloaded-at ISO8601 [--no-upload]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import itertools
import json
import logging
import math
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from jobs import easydata as ed
from jobs import us_macro as um
from jobs.common import (
    DATA_DIR,
    REPO_ROOT,
    HttpResponse,
    git_info,
    hf_download,
    upload_to_hf,
)
from jobs.easydata import PKT
from jobs.us_macro import UsMacroError

log = logging.getLogger("jobs.macro_brent")

STREAM = "macro"
DATASET = "brent"
HF_PREFIX = "macro/brent"
LOCAL_ROOT = DATA_DIR / "macro" / "brent"
PROCESSED_REL = "processed/brent.parquet"
SCRIPT = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()

PAGE_URL = "https://www.worldbank.org/en/research/commodity-markets"
XLSX_HOST = "thedocs.worldbank.org"
XLSX_NAME = "CMO-Historical-Data-Monthly.xlsx"
LINK_TEXT = "Monthly prices"
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIN_INTERVAL = 2.0  # seconds between requests to one host
TIMEOUT = 120.0

ACQ_FETCHED = "fetched"
ACQ_MANUAL = "manual_download"

MAX_PAGE_BYTES = 10 * 1024 * 1024
MAX_XLSX_BYTES = 25 * 1024 * 1024  # the 2026-11-03 workbook is 0.59 MB
MAX_PART_BYTES = 50 * 1024 * 1024  # per decompressed part; the largest is 2.4 MB

PRICES_SHEET = "Monthly Prices"
INDICES_SHEET = "Monthly Indices"
DESCRIPTION_SHEET = "Description"
PERIOD_COL = "A"
VALUE_COL = "C"
HEADER_ROW = 5
UNIT_ROW = 6
FIRST_DATA_ROW = 7

#: Reviewed texts from the workbook updated 2026-11-03.
EXPECTED_A1 = "World Bank Commodity Price Data (The Pink Sheet)"
EXPECTED_A2 = "monthly prices in nominal US dollars, 1960 to present"
SERIES_HEADER = "Crude oil, Brent"  # Monthly Prices!C5
UNIT_HEADER = "($/bbl)"  # Monthly Prices!C6
UNIT = "$/bbl"
DESCRIPTION_PREFIX = "Crude oil, UK Brent"  # Description column B, row 8 in the reviewed file
REVIEWED_DESCRIPTION = "Crude oil, UK Brent 38` API."
REVIEWED_SOURCE_CREDIT = (
    "Bloomberg Finance L.P. Finance L.P.; Energy Intelligence Group (EIG); "
    "Organization of Petroleum Exporting Countries (OPEC); World Bank."
)
#: T8 with the repeated "Finance L.P." removed; the verbatim text goes in the manifest.
SOURCE_CREDIT = (
    "Bloomberg Finance L.P.; Energy Intelligence Group (EIG); "
    "Organization of Petroleum Exporting Countries (OPEC); World Bank"
)

SERIES_KEY = "pinksheet_crude_brent"
NA_MARKERS = ("..", "…")  # the 2026-11-03 workbook uses "…" in other columns
FIRST_MONTH = "1960M01"
MIN_DATA_ROWS = 600  # truncation guard; the reviewed file has 802
LOW, HIGH = 1.0, 200.0  # reviewed range 1.2 (1970M01) to 133.9 (2008M07)
MAX_LOG_MOVE = 0.5
REVIEWED_MOVES = frozenset({"1974M01", "2020M03"})  # +1.15 and -0.51, reviewed
MAX_UPDATE_AGE_DAYS = 45
RULE_DAY = 10
REVISION_TOLERANCE = 1e-6

BASIS_RULE = "pinksheet_m_plus_1_day10"
BASIS_UPDATED = "pinksheet_updated_on_plus_1d"
PUBLISHED_AT_BASES = (BASIS_RULE, BASIS_UPDATED)

LICENCE = (
    "Creative Commons Attribution 4.0 International (CC BY 4.0), per the World Bank commodity markets page "
    f"({PAGE_URL}), which links to https://datacatalog.worldbank.org/public-licenses#cc-by"
)
LICENCE_NOTE = (
    "The workbook itself contains no licence text. For Brent it credits third-party vendors "
    "(Bloomberg Finance L.P.; Energy Intelligence Group (EIG); OPEC) as well as the World Bank; "
    "the citation names all four."
)
RAW_SNAPSHOT_NOTE = (
    f"The raw snapshot is the whole {XLSX_NAME} workbook exactly as received (every sheet and "
    "commodity), not only the Brent column. Only Monthly Prices column C (Brent) is parsed into "
    "interim and processed."
)
CITATION = (
    'The World Bank: World Bank Commodity Price Data (The Pink Sheet), monthly prices, "Crude oil, Brent" '
    "($/bbl), {first} to {last}: {credit}. Updated on {updated}; {retrieval}. Licence: CC BY 4.0."
)
NOTES = (
    "World Bank Pink Sheet monthly workbook (CMO-Historical-Data-Monthly.xlsx), Brent only "
    "(Monthly Prices column C, $/bbl). Long format, one row per month with a value; months marked "
    "'..' or '…' are kept in interim only and listed in the run log. Licence CC BY 4.0 per the "
    "commodity markets page; the workbook has no licence text and credits Bloomberg, EIG and OPEC "
    "for Brent. The raw snapshot is the whole workbook. Latest vintage only; each run's raw workbook "
    "is kept (append_only_snapshot); revisions above 1e-6 against the previous run are listed in the "
    "run log. published_at = 10th of M+1 at 23:59:59 Asia/Karachi in UTC (basis "
    "pinksheet_m_plus_1_day10), or for months first seen after the dataset's first run the later of "
    "that and the workbook's 'Updated on' date + 1 day (basis pinksheet_updated_on_plus_1d). "
    "acquisition_method: fetched (page + workbook over verified TLS) or manual_download "
    "(browser download, --xlsx-file)."
)

_TS = pa.timestamp("s", tz="UTC")
INTERIM_SCHEMA = pa.schema(
    [
        ("row", pa.int32()),
        ("period_text", pa.string()),
        ("cell_ref", pa.string()),
        ("cell_type", pa.string()),  # null when the cell is absent
        ("value_text", pa.string()),  # <v> text or resolved string, as read
        ("formula", pa.bool_()),
        ("raw_file", pa.string()),
        ("run_id", pa.string()),
    ]
)
PROCESSED_SCHEMA = pa.schema(
    [
        ("series_key", pa.string()),
        ("series_name", pa.string()),  # C5 as read
        ("unit", pa.string()),
        ("period", pa.string()),  # "2026M10"
        ("observation_month", pa.date32()),  # first day of the month
        ("value", pa.float64()),
        ("published_at", _TS),
        ("published_at_basis", pa.string()),
        ("published_at_rule", _TS),  # the rule date alone
        ("first_seen_at", _TS),
        ("first_seen_run_id", pa.string()),
        ("first_seen_after_initial_run", pa.bool_()),
        ("first_seen_source_updated_on", pa.date32()),
        ("source_updated_on", pa.date32()),  # Monthly Prices!A4
        ("source_url", pa.string()),
        ("source_sha256", pa.string()),
        ("source_cell", pa.string()),
        ("acquisition_method", pa.string()),
        ("retrieved_at", _TS),  # fetch time, or --downloaded-at
        ("raw_file", pa.string()),
        ("run_id", pa.string()),
    ]
)
PREVIOUS_COLUMNS = (
    "period",
    "value",
    "source_updated_on",
    "source_url",
    "source_sha256",
    "first_seen_at",
    "first_seen_run_id",
    "first_seen_after_initial_run",
    "first_seen_source_updated_on",
)

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CELL_RE = re.compile(r"^([A-Z]{1,3})([1-9]\d*)$")
_PERIOD_RE = re.compile(r"^(\d{4})M(0[1-9]|1[0-2])$")
_UPDATED_ON_RE = re.compile(r"^Updated on ([A-Za-z]+) (\d{1,2}), (\d{4})$")
_UPDATED_AS_OF_RE = re.compile(r"^Updated as of:\s*([A-Za-z]+) (\d{1,2}), (\d{4})$")


class BrentError(RuntimeError):
    """The run must stop."""


def _today() -> date:
    """Today in Pakistan time. A function so tests can fix the date."""
    return um.today_pkt()


def _now() -> datetime:
    """Now in UTC, whole seconds. A function so tests can fix it."""
    return datetime.now(UTC).replace(microsecond=0)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------
# Months and published_at
# --------------------------------------------------------------------------


def month_start(period: str) -> date:
    m = _PERIOD_RE.match(period)
    if not m:
        raise BrentError(f"period {period!r} is not YYYYMmm")
    return date(int(m.group(1)), int(m.group(2)), 1)


def month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def period_of(d: date) -> str:
    return f"{d.year}M{d.month:02d}"


def add_months(d: date, n: int) -> date:
    i = month_index(d) + n
    return date(i // 12, i % 12 + 1, 1)


def month_end(d: date) -> date:
    return add_months(d, 1) - timedelta(days=1)


def rule_day(month: date) -> date:
    """The 10th of the month after ``month``."""
    nxt = add_months(month, 1)
    return date(nxt.year, nxt.month, RULE_DAY)


def rule_date(month: date) -> datetime:
    return um.end_of_day_pkt(rule_day(month))


def _parse_long_date(m: re.Match[str], what: str) -> date:
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date()
    except ValueError:
        raise BrentError(f"{what}: unrecognised date {m.group(0)!r}") from None


def parse_updated_on(text: str | None, what: str = f"{PRICES_SHEET}!A4") -> date:
    m = _UPDATED_ON_RE.match((text or "").strip())
    if not m:
        raise BrentError(f"{what}: expected 'Updated on <Month> <D>, <YYYY>', got {text!r}")
    return _parse_long_date(m, what)


# --------------------------------------------------------------------------
# Source URL (link discovery and the manual fallback)
# --------------------------------------------------------------------------


def check_source_url(url: str, what: str) -> str:
    """https, host exactly thedocs.worldbank.org, path ending in the workbook name."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise BrentError(f"{what}: {url!r} is not https")
    if parts.netloc.lower() != XLSX_HOST:
        raise BrentError(f"{what}: host of {url!r} is not {XLSX_HOST}")
    if not parts.path.endswith("/" + XLSX_NAME):
        raise BrentError(f"{what}: path of {url!r} does not end in /{XLSX_NAME}")
    if parts.query or parts.fragment:
        raise BrentError(f"{what}: {url!r} has a query or fragment; give the plain file URL")
    return url


@dataclass
class _Anchor:
    href: str
    start_tag: str
    text: list[str] = field(default_factory=list)


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[_Anchor] = []
        self._open: _Anchor | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        self._open = _Anchor(href, self.get_starttag_text() or "") if href else None
        if self._open is not None:
            self.anchors.append(self._open)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._open = None

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._open.text.append(data)


def discover_link(page_html: str, page_url: str) -> tuple[str, dict[str, Any], list[str]]:
    """The workbook URL from the commodity markets page, the evidence for the
    run log, and warnings. Stops unless exactly one distinct URL matches."""
    parser = _LinkParser()
    parser.feed(page_html)
    parser.close()
    matches: dict[str, list[_Anchor]] = {}
    for a in parser.anchors:
        url = urllib.parse.urljoin(page_url, a.href.strip())
        if urllib.parse.urlsplit(url).path.endswith("/" + XLSX_NAME):
            matches.setdefault(url, []).append(a)
    if len(matches) != 1:
        raise BrentError(
            f"commodity markets page: expected exactly one link to {XLSX_NAME}, found {len(matches)}: {sorted(matches)}"
        )
    url, anchors = next(iter(matches.items()))
    check_source_url(url, "commodity markets page link")
    texts = sorted({" ".join("".join(a.text).split()) for a in anchors})
    warnings = []
    if texts != [LINK_TEXT]:
        warnings.append(f"workbook link text is {texts}, expected [{LINK_TEXT!r}]")
    evidence = {
        "matched_anchor": anchors[0].start_tag + "".join(anchors[0].text) + "</a>",
        "link_text": texts,
        "links_to_same_url": len(anchors),
    }
    return url, evidence, warnings


def parse_downloaded_at(text: str, now: datetime) -> datetime:
    try:
        when = datetime.fromisoformat(text.strip())
    except ValueError:
        raise BrentError(f"--downloaded-at {text!r} is not ISO 8601") from None
    if when.tzinfo is None:
        raise BrentError(f"--downloaded-at {text!r} has no UTC offset; give e.g. 2026-12-03T10:15:00+05:00")
    when = when.astimezone(UTC).replace(microsecond=0)
    if when > now:
        raise BrentError(f"--downloaded-at {text!r} is in the future")
    return when


# --------------------------------------------------------------------------
# xlsx reader (standard library, in memory)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    ref: str
    col: str
    row: int
    type: str  # n, s, inlineStr, str, e, b, d
    text: str | None  # <v> text, or the resolved string
    formula: bool


def _xml(data: bytes, what: str) -> ET.Element:
    um.check_no_dtd(data, what)
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise BrentError(f"{what}: XML does not parse: {exc}") from None


def _string_item(el: ET.Element) -> str:
    """Text of a shared-string item or inline string: ``t`` plus rich-text
    runs ``r/t`` (phonetic runs left out)."""
    parts = [t.text or "" for t in el.findall(f"{_M}t")]
    parts += [t.text or "" for t in el.findall(f"{_M}r/{_M}t")]
    return "".join(parts)


class Workbook:
    """An .xlsx held in memory. Reads only the parts named by the workbook
    relationships, never extracts to disk, caps every part's size and refuses
    DTDs and unsafe part targets."""

    def __init__(self, data: bytes, what: str = "workbook") -> None:
        self.what = what
        if len(data) > MAX_XLSX_BYTES:
            raise BrentError(f"{what}: {len(data)} bytes (limit {MAX_XLSX_BYTES})")
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise BrentError(f"{what}: not an xlsx (zip) file") from None
        names = [i.filename for i in self._zip.infolist()]
        if len(set(names)) != len(names):
            raise BrentError(f"{what}: duplicate part names")
        self._names = set(names)
        wb = _xml(self._part("xl/workbook.xml"), f"{what} xl/workbook.xml")
        rels = _xml(self._part("xl/_rels/workbook.xml.rels"), f"{what} workbook rels")
        self._rels = {r.get("Id"): (r.get("Type") or "", r.get("Target") or "") for r in rels.findall(f"{_PR}Relationship")}
        sheets_el = wb.find(f"{_M}sheets")
        self.sheets: dict[str, str] = {}
        for s in [] if sheets_el is None else sheets_el.findall(f"{_M}sheet"):
            rid = s.get(f"{_R}id")
            if rid not in self._rels:
                raise BrentError(f"{what}: sheet {s.get('name')!r} has no relationship {rid!r}")
            self.sheets[s.get("name") or ""] = self._rels[rid][1]
        self.shared: list[str] | None = None
        shared_targets = [t for typ, t in self._rels.values() if typ.endswith("/sharedStrings")]
        if shared_targets:
            part = self._safe(shared_targets[0])
            root = _xml(self._part(part), f"{what} {part}")
            self.shared = [_string_item(si) for si in root.findall(f"{_M}si")]

    def _safe(self, target: str) -> str:
        if not target or ".." in target or target.startswith(("/", "\\")) or "\\" in target or ":" in target:
            raise BrentError(f"{self.what}: unsafe part target {target!r}")
        return "xl/" + target

    def _part(self, name: str) -> bytes:
        if name not in self._names:
            raise BrentError(f"{self.what}: part {name} is missing")
        info = self._zip.getinfo(name)
        if info.file_size > MAX_PART_BYTES:
            raise BrentError(f"{self.what}: {name} is {info.file_size} bytes (limit {MAX_PART_BYTES})")
        try:
            with self._zip.open(info) as fh:
                body = fh.read(MAX_PART_BYTES + 1)
        except (RuntimeError, NotImplementedError, OSError, EOFError, zipfile.BadZipFile, zlib.error) as exc:
            raise BrentError(f"{self.what}: {name} cannot be read ({type(exc).__name__}: {exc})") from None
        if len(body) > MAX_PART_BYTES:
            raise BrentError(f"{self.what}: {name} is larger than {MAX_PART_BYTES} bytes")
        return body

    def cells(self, sheet: str, keep: Callable[[str, int], bool]) -> dict[str, Cell]:
        if sheet not in self.sheets:
            raise BrentError(f"{self.what}: sheet {sheet!r} missing; sheets: {sorted(self.sheets)}")
        part = self._safe(self.sheets[sheet])
        root = _xml(self._part(part), f"{self.what} {sheet}")
        out: dict[str, Cell] = {}
        for c in root.iter(f"{_M}c"):
            ref = c.get("r") or ""
            m = _CELL_RE.match(ref)
            if not m:
                raise BrentError(f"{self.what} {sheet}: cell without a usable reference ({ref!r})")
            col, row = m.group(1), int(m.group(2))
            if not keep(col, row):
                continue
            typ = c.get("t") or "n"
            v = c.find(f"{_M}v")
            text: str | None
            if typ == "s":
                text = None
                if v is not None and v.text is not None:
                    if self.shared is None:
                        raise BrentError(f"{self.what} {sheet}!{ref}: shared string but no sharedStrings part")
                    try:
                        text = self.shared[int(v.text)]
                    except (ValueError, IndexError):
                        raise BrentError(f"{self.what} {sheet}!{ref}: bad shared string index {v.text!r}") from None
            elif typ == "inlineStr":
                is_ = c.find(f"{_M}is")
                text = None if is_ is None else _string_item(is_)
            else:
                text = None if v is None else v.text
            out[ref] = Cell(ref, col, row, typ, text, c.find(f"{_M}f") is not None)
        return out


# --------------------------------------------------------------------------
# Workbook checks
# --------------------------------------------------------------------------


def _text_of(cells: dict[str, Cell], ref: str) -> str | None:
    c = cells.get(ref)
    return None if c is None or c.text is None else c.text


@dataclass
class Header:
    updated_on: date
    series_name: str
    description: str
    description_row: int
    source_credit: str | None
    warnings: list[str]


def check_header(book: Workbook, prices: dict[str, Cell]) -> Header:
    warnings: list[str] = []
    for ref, expected in (("A1", EXPECTED_A1), ("A2", EXPECTED_A2)):
        got = _text_of(prices, ref)
        if got != expected:
            warnings.append(f"{PRICES_SHEET}!{ref} changed: {got!r} (reviewed: {expected!r})")
    c5 = _text_of(prices, f"{VALUE_COL}{HEADER_ROW}")
    if c5 != SERIES_HEADER:
        elsewhere = sorted(c.col for c in prices.values() if c.row == HEADER_ROW and c.text == SERIES_HEADER)
        hint = f"; {SERIES_HEADER!r} is in column {', '.join(elsewhere)} (not followed)" if elsewhere else ""
        raise BrentError(f"{PRICES_SHEET}!C5 is {c5!r}, expected {SERIES_HEADER!r}{hint}")
    c6 = _text_of(prices, f"{VALUE_COL}{UNIT_ROW}")
    if c6 != UNIT_HEADER:
        raise BrentError(f"{PRICES_SHEET}!C6 is {c6!r}, expected {UNIT_HEADER!r}")
    updated_on = parse_updated_on(_text_of(prices, "A4"))

    if INDICES_SHEET in book.sheets:
        a4 = _text_of(book.cells(INDICES_SHEET, lambda col, row: (col, row) == ("A", 4)), "A4")
        try:
            other = parse_updated_on(a4, f"{INDICES_SHEET}!A4")
        except BrentError:
            warnings.append(f"{INDICES_SHEET}!A4 is {a4!r}; not an 'Updated on' date")
        else:
            if other != updated_on:
                warnings.append(f"{INDICES_SHEET}!A4 date {other} differs from {PRICES_SHEET}!A4 {updated_on}")
    else:
        warnings.append(f"sheet {INDICES_SHEET!r} missing; its A4 date was not compared")

    desc = book.cells(DESCRIPTION_SHEET, lambda col, row: col in ("A", "B", "T"))
    as_of = [(c.ref, m) for c in desc.values() if c.col == "A" and (m := _UPDATED_AS_OF_RE.match((c.text or "").strip()))]
    if len(as_of) != 1:
        warnings.append(f"{DESCRIPTION_SHEET}: {len(as_of)} 'Updated as of' cells in column A, expected 1")
    else:
        ref, m = as_of[0]
        other = _parse_long_date(m, f"{DESCRIPTION_SHEET}!{ref}")
        if other != updated_on:
            warnings.append(f"{DESCRIPTION_SHEET}!{ref} date {other} differs from {PRICES_SHEET}!A4 {updated_on}")

    rows = sorted(c.row for c in desc.values() if c.col == "B" and (c.text or "").startswith(DESCRIPTION_PREFIX))
    if len(rows) != 1:
        raise BrentError(f"{DESCRIPTION_SHEET}: {len(rows)} rows whose B starts {DESCRIPTION_PREFIX!r} (rows {rows}); expected 1")
    row = rows[0]
    description = _text_of(desc, f"B{row}") or ""
    credit = _text_of(desc, f"T{row}")
    if description != REVIEWED_DESCRIPTION:
        warnings.append(f"{DESCRIPTION_SHEET}!B{row} changed: {description!r} (reviewed: {REVIEWED_DESCRIPTION!r}); re-check the attribution")
    if credit != REVIEWED_SOURCE_CREDIT:
        warnings.append(f"{DESCRIPTION_SHEET}!T{row} changed: {credit!r} (reviewed: {REVIEWED_SOURCE_CREDIT!r}); re-check the attribution")
    return Header(updated_on, c5, description, row, credit, warnings)


def data_rows(prices: dict[str, Cell], *, raw_file: str, run_id: str) -> list[dict[str, Any]]:
    """Interim rows: every row from FIRST_DATA_ROW with an A or C cell, as read."""
    by_row: dict[int, dict[str, Cell]] = {}
    for c in prices.values():
        if c.row >= FIRST_DATA_ROW and c.col in (PERIOD_COL, VALUE_COL):
            by_row.setdefault(c.row, {})[c.col] = c
    out = []
    for row in sorted(by_row):
        a, v = by_row[row].get(PERIOD_COL), by_row[row].get(VALUE_COL)
        a_text = None if a is None else a.text
        v_text = None if v is None else v.text
        if (a_text is None or not a_text.strip()) and (v_text is None or not v_text.strip()):
            continue  # an empty formatted row
        out.append(
            {
                "row": row,
                "period_text": a_text,
                "cell_ref": f"{VALUE_COL}{row}",
                "cell_type": None if v is None else v.type,
                "value_text": v_text,
                "formula": False if v is None else v.formula,
                "raw_file": raw_file,
                "run_id": run_id,
            }
        )
    return out


@dataclass
class Observation:
    period: str
    month: date
    value: float
    cell: str


def validate(
    interim: list[dict[str, Any]], *, updated_on: date, retrieved_on: date
) -> tuple[list[Observation], list[str], dict[str, Any]]:
    """Observations (months with a value), warnings and the report."""
    warnings: list[str] = []
    if updated_on > retrieved_on + timedelta(days=1):
        raise BrentError(f"{PRICES_SHEET}!A4 date {updated_on} is after the retrieval date {retrieved_on} + 1 day")
    if len(interim) < MIN_DATA_ROWS:
        raise BrentError(f"{PRICES_SHEET}: {len(interim)} data rows, expected at least {MIN_DATA_ROWS} (truncated?)")

    months: list[date] = []
    obs: list[Observation] = []
    na: list[str] = []
    formulas: list[str] = []
    for r in interim:
        text = (r["period_text"] or "").strip()
        if not _PERIOD_RE.match(text):
            raise BrentError(f"{PRICES_SHEET}!A{r['row']}: period {r['period_text']!r} is not YYYYMmm")
        month = month_start(text)
        months.append(month)
        ref, typ, raw = r["cell_ref"], r["cell_type"], r["value_text"]
        if r["formula"]:
            formulas.append(ref)
        if typ == "e":
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): error cell {raw!r}")
        if raw is None or not raw.strip():
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): blank value")
        if typ in ("s", "inlineStr", "str"):
            if raw.strip() in NA_MARKERS:
                na.append(text)
                continue
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): text value {raw!r}")
        if typ != "n":
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): cell type {typ!r}, expected a number")
        try:
            value = float(raw)
        except ValueError:
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): non-numeric value {raw!r}") from None
        if not math.isfinite(value) or value <= 0:
            raise BrentError(f"{PRICES_SHEET}!{ref} ({text}): value {raw!r} is not a positive number")
        obs.append(Observation(text, month, value, ref))
    obs.sort(key=lambda o: o.month)

    dupes = um.duplicates(months)
    if dupes:
        raise BrentError(f"{PRICES_SHEET}: duplicate month(s) {[period_of(date.fromisoformat(d)) for d in dupes]}")
    ordered = sorted(months)
    missing = [
        period_of(add_months(a, k)) for a, b in itertools.pairwise(ordered) for k in range(1, month_index(b) - month_index(a))
    ]
    if missing:
        raise BrentError(f"{PRICES_SHEET}: missing month(s) inside the span: {ed.listed(missing)}")
    first, latest = ordered[0], ordered[-1]
    updated_month = updated_on.replace(day=1)
    if latest >= updated_month:
        raise BrentError(f"{PRICES_SHEET}: latest month {period_of(latest)} is not before the A4 month {period_of(updated_month)}")
    if not obs:
        raise BrentError(f"{PRICES_SHEET}: no month has a value")

    if period_of(first) != FIRST_MONTH:
        warnings.append(f"first month is {period_of(first)}, expected {FIRST_MONTH}")
    if latest < add_months(updated_month, -1):
        warnings.append(f"latest month {period_of(latest)} is earlier than the month before the A4 date {updated_on}")
    age = (retrieved_on - updated_on).days
    if age > MAX_UPDATE_AGE_DAYS:
        warnings.append(f"A4 date {updated_on} is {age} days before retrieval ({retrieved_on}); a release may have been missed")
    if updated_on > rule_day(latest):
        warnings.append(
            f"A4 date {updated_on} is after the published_at rule date {rule_day(latest)} for {period_of(latest)}; "
            "the release came later than the rule assumes"
        )
    um.warn_list(warnings, "month(s) marked not available (left out of processed)", na)
    out_of_range = [f"{o.period} ({o.value:g})" for o in obs if not LOW <= o.value <= HIGH]
    um.warn_list(warnings, f"value(s) outside {LOW:g} to {HIGH:g}", out_of_range)
    moves = []
    for p, c in itertools.pairwise(obs):
        change = math.log(c.value / p.value)
        if abs(change) > MAX_LOG_MOVE and c.period not in REVIEWED_MOVES:
            moves.append(f"{c.period} ({p.value:g} -> {c.value:g}, log {change:+.2f})")
    um.warn_list(warnings, f"month-on-month log move(s) above {MAX_LOG_MOVE:g}, not reviewed", moves)
    um.warn_list(warnings, f"formula cell(s) in column {VALUE_COL} (cached value used)", formulas)

    report = {
        "data_rows": len(interim),
        "months_with_value": len(obs),
        "first_month": period_of(first),
        "last_month": period_of(latest),
        "months_not_available": na,
        "out_of_range": out_of_range,
        "large_moves": moves,
        "formula_cells": formulas,
    }
    return obs, warnings, report


# --------------------------------------------------------------------------
# Previous run: first-seen dates, published_at, revisions
# --------------------------------------------------------------------------


def load_previous(*, upload: bool) -> pa.Table | None:
    """The previous processed table (HF when uploading, else local disk), or
    ``None``. Any failure to read an existing file stops the run:
    first-seen dates depend on it."""
    try:
        if upload:
            remote = hf_download(f"{HF_PREFIX}/{PROCESSED_REL}")
            table = None if remote is None else pq.read_table(remote)
        else:
            local = LOCAL_ROOT / PROCESSED_REL
            table = pq.read_table(local) if local.is_file() else None
    except Exception as exc:  # noqa: BLE001 - reported and the run stops
        raise BrentError(
            f"could not load the previous processed file ({type(exc).__name__}: {exc}); "
            "first_seen_at depends on it, so the run stops"
        ) from None
    if table is not None:
        missing = [c for c in PREVIOUS_COLUMNS if c not in table.column_names]
        if missing:
            raise BrentError(f"previous processed file lacks columns {missing}")
    return table


def apply_first_seen(
    rows: list[dict[str, Any]], previous: pa.Table | None, *, retrieved_at: datetime, run_id: str, updated_on: date
) -> None:
    """Set first-seen fields and ``published_at`` on ``rows`` in place."""
    prev: dict[str, dict[str, Any]] = {}
    if previous is not None:
        cols = ["period", "first_seen_at", "first_seen_run_id", "first_seen_after_initial_run", "first_seen_source_updated_on"]
        prev = {r["period"]: r for r in previous.select(cols).to_pylist()}
    for r in rows:
        p = prev.get(r["period"])
        if p is not None:
            r["first_seen_at"] = p["first_seen_at"]
            r["first_seen_run_id"] = p["first_seen_run_id"]
            r["first_seen_after_initial_run"] = bool(p["first_seen_after_initial_run"])
            r["first_seen_source_updated_on"] = p["first_seen_source_updated_on"]
        else:
            r["first_seen_at"] = retrieved_at
            r["first_seen_run_id"] = run_id
            r["first_seen_after_initial_run"] = previous is not None
            r["first_seen_source_updated_on"] = updated_on
        rule = rule_date(r["observation_month"])
        r["published_at_rule"] = rule
        published, basis = rule, BASIS_RULE
        if r["first_seen_after_initial_run"] and r["first_seen_source_updated_on"] is not None:
            bound = um.end_of_day_pkt(r["first_seen_source_updated_on"] + timedelta(days=1))
            if bound > rule:
                published, basis = bound, BASIS_UPDATED
        r["published_at"] = published
        r["published_at_basis"] = basis


def _num(v: float | None) -> str:
    return "null" if v is None else f"{v:.6g}"


def diff_previous(
    previous: pa.Table | None,
    rows: list[dict[str, Any]],
    *,
    updated_on: date,
    na_months: Sequence[str],
    source_url: str,
    source_sha256: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """(summary for the manifest, full lists for the run log, warnings)."""
    if previous is None:
        return {"previous": None}, {"previous": None}, []
    prev_rows = previous.select(["period", "value", "source_updated_on", "source_url", "source_sha256"]).to_pylist()
    prev = {r["period"]: r for r in prev_rows}
    prev_updated = max((r["source_updated_on"] for r in prev_rows if r["source_updated_on"] is not None), default=None)
    latest_prev = [r for r in prev_rows if r["source_updated_on"] == prev_updated]
    prev_urls = sorted({r["source_url"] for r in latest_prev if r["source_url"]})
    prev_shas = sorted({r["source_sha256"] for r in latest_prev if r["source_sha256"]})
    prev_max = max((month_index(month_start(p)) for p in prev), default=-1)
    cur = {r["period"]: r for r in rows}
    na = set(na_months)

    details: dict[str, list[dict[str, Any]]] = {k: [] for k in ("changed", "removed", "became_not_available", "added", "backfilled")}
    for period in sorted(prev.keys() & cur.keys()):
        p, c = prev[period]["value"], cur[period]["value"]
        if p is None or abs(c - p) > REVISION_TOLERANCE:
            details["changed"].append({"period": period, "previous": p, "current": c, "change": None if p is None else c - p})
    for period in sorted(prev.keys() - cur.keys()):
        kind = "became_not_available" if period in na else "removed"
        details[kind].append({"period": period, "previous": prev[period]["value"]})
    for period in sorted(cur.keys() - prev.keys()):
        kind = "backfilled" if month_index(month_start(period)) <= prev_max else "added"
        details[kind].append({"period": period, "current": cur[period]["value"]})

    warnings: list[str] = []
    parts = []
    if details["changed"]:
        measurable = [c for c in details["changed"] if c["change"] is not None]
        big = max(measurable, key=lambda c: abs(c["change"])) if measurable else details["changed"][0]
        delta = "" if big["change"] is None else f", {big['change']:+.6g}"
        parts.append(f"{len(details['changed'])} revised (largest {big['period']}: {_num(big['previous'])} -> {_num(big['current'])}{delta})")
    for kind, label in (("removed", "removed"), ("became_not_available", "became not available"), ("backfilled", "back-filled")):
        if details[kind]:
            parts.append(f"{len(details[kind])} {label}")
    if parts:
        warnings.append("Brent since previous run: " + "; ".join(parts) + " (full list in run log)")
    moved = sum(len(details[k]) for k in ("changed", "removed", "became_not_available", "backfilled"))
    if moved and prev_updated == updated_on:
        warnings.append(f"values moved since previous run ({moved} change(s)) but the A4 date did not change ({updated_on}); check the raw workbooks")
    if prev_updated is not None and updated_on < prev_updated:
        warnings.append(f"A4 date went back from {prev_updated} to {updated_on}")
    same_sha = prev_shas == [source_sha256]
    if prev_updated == updated_on and not same_sha:
        warnings.append(f"workbook differs from the previous run's (SHA-256) but the A4 date did not change ({updated_on})")
    if same_sha:
        log.info("workbook is identical to the previous run's (SHA-256 %s); snapshot kept", source_sha256)
    summary = {
        "previous": "loaded",
        "previous_source_updated_on": None if prev_updated is None else prev_updated.isoformat(),
        "previous_source_url": prev_urls,
        "same_url": prev_urls == [source_url],
        "same_sha256": same_sha,
        **{k: len(v) for k, v in details.items()},
    }
    return summary, {"previous": "loaded", **details}, warnings


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ManualInput:
    path: Path
    source_url: str
    downloaded_at: str  # as given; parsed and checked in the run


def tls_failure_message(what: str, url: str, detail: str) -> str:
    host = urllib.parse.urlsplit(url).netloc
    return (
        f"{what}: TLS certificate verification failed for {host} ({detail}). Verification stays on: this "
        f"loader never turns it off. {XLSX_HOST}, which serves the workbook, failed this way on 2026-11-28 "
        "(see docs/data-sources.md, macro_brent). Use the manual fallback: download "
        f'{XLSX_NAME} in a browser from the "{LINK_TEXT}" link on {PAGE_URL}, then run '
        "python -m jobs.macro_brent --xlsx-file PATH --source-url URL --downloaded-at ISO8601 [--no-upload]"
    )


def _is_tls_verification_error(text: str) -> bool:
    return "CERTIFICATE_VERIFY_FAILED" in text or "certificate verify failed" in text.lower()


def _get(url: str, what: str, max_bytes: int) -> HttpResponse:
    try:
        resp = um.get(url, None, what=what, min_interval=MIN_INTERVAL, timeout=TIMEOUT)
    except UsMacroError as exc:
        if _is_tls_verification_error(str(exc)):
            raise BrentError(tls_failure_message(what, url, str(exc))) from None
        raise
    if len(resp.content) > max_bytes:
        raise BrentError(f"{what}: {len(resp.content)} bytes (limit {max_bytes})")
    return resp


def run(*, upload: bool, manual: ManualInput | None = None) -> int:
    try:
        return _run(upload=upload, manual=manual)
    except (BrentError, UsMacroError, ed.EasyDataError) as exc:
        log.error("%s", exc)
        return 1


def _run(*, upload: bool, manual: ManualInput | None) -> int:
    run_at = _now()
    run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
    fetch_date = run_at.date().isoformat()
    warnings: list[str] = []
    page: HttpResponse | None = None
    page_evidence: dict[str, Any] | None = None

    # 1. Get the workbook (nothing is written until it is in hand).
    if manual is not None:
        method = ACQ_MANUAL
        source_url = check_source_url(manual.source_url, "--source-url")
        retrieved_at = parse_downloaded_at(manual.downloaded_at, run_at)
        retrieved_on = retrieved_at.astimezone(PKT).date()
        if not manual.path.is_file():
            raise BrentError(f"--xlsx-file {manual.path.name!r} is not a file")
        size = manual.path.stat().st_size
        if size > MAX_XLSX_BYTES:
            raise BrentError(f"--xlsx-file: {size} bytes (limit {MAX_XLSX_BYTES})")
        xlsx = manual.path.read_bytes()
        final_url: str | None = None
        content_type: str | None = None
        http_status: int | None = None
    else:
        method = ACQ_FETCHED
        page = _get(PAGE_URL, "commodity markets page", MAX_PAGE_BYTES)
        source_url, page_evidence, link_warnings = discover_link(page.text(), page.url)
        warnings += link_warnings
        log.info("workbook link: %s", source_url)
        resp = _get(source_url, "Pink Sheet workbook", MAX_XLSX_BYTES)
        xlsx = resp.content
        retrieved_at = run_at
        retrieved_on = _today()
        final_url, http_status = resp.url, resp.status
        content_type = resp.headers.get("content-type")
        if (content_type or "").split(";")[0].strip().lower() != XLSX_CONTENT_TYPE:
            warnings.append(f"workbook Content-Type is {content_type!r}, expected {XLSX_CONTENT_TYPE!r}")
        if urllib.parse.urlsplit(final_url).netloc.lower() != XLSX_HOST:
            warnings.append(f"workbook request ended at {final_url!r}, not on {XLSX_HOST}")
    sha = _sha256(xlsx)

    # 2. Raw, unmodified.
    raw_dir = LOCAL_ROOT / "raw" / f"fetch_date={fetch_date}"
    run_files: list[Path] = []
    if page is not None:
        run_files.append(ed.write_new(raw_dir / f"{run_id}_commodity-markets.html", page.content))
    xlsx_path = ed.write_new(raw_dir / f"{run_id}_{XLSX_NAME}", xlsx)
    run_files.append(xlsx_path)
    raw_rel = xlsx_path.relative_to(LOCAL_ROOT).as_posix()

    # 3. Open the workbook, check the header and the Description row.
    book = Workbook(xlsx, XLSX_NAME)
    prices = book.cells(PRICES_SHEET, lambda col, row: row <= UNIT_ROW or col in (PERIOD_COL, VALUE_COL))
    header = check_header(book, prices)
    warnings += header.warnings

    # 4. Interim (every data row as read).
    interim = data_rows(prices, raw_file=raw_rel, run_id=run_id)
    run_files.append(
        ed.write_table(
            pa.Table.from_pylist(interim, schema=INTERIM_SCHEMA),
            LOCAL_ROOT / "interim" / f"fetch_date={fetch_date}" / f"observations-{run_id}.parquet",
        )
    )

    # 5. Validate.
    obs, check_warnings, report = validate(interim, updated_on=header.updated_on, retrieved_on=retrieved_on)
    warnings += check_warnings
    processed = [
        {
            "series_key": SERIES_KEY,
            "series_name": header.series_name,
            "unit": UNIT,
            "period": o.period,
            "observation_month": o.month,
            "value": o.value,
            "source_updated_on": header.updated_on,
            "source_url": source_url,
            "source_sha256": sha,
            "source_cell": f"{PRICES_SHEET}!{o.cell}",
            "acquisition_method": method,
            "retrieved_at": retrieved_at,
            "raw_file": raw_rel,
            "run_id": run_id,
        }
        for o in obs
    ]

    # 6. First seen, published_at, revisions.
    previous = load_previous(upload=upload)
    apply_first_seen(processed, previous, retrieved_at=retrieved_at, run_id=run_id, updated_on=header.updated_on)
    revisions, revision_details, revision_warnings = diff_previous(
        previous,
        processed,
        updated_on=header.updated_on,
        na_months=report["months_not_available"],
        source_url=source_url,
        source_sha256=sha,
    )
    warnings += revision_warnings
    run_files.append(ed.write_table(pa.Table.from_pylist(processed, schema=PROCESSED_SCHEMA), LOCAL_ROOT / PROCESSED_REL))

    # 7. Run log.
    first_month, last_month = obs[0].month, obs[-1].month
    if method == ACQ_FETCHED:
        retrieval = f'retrieved {retrieved_at.strftime("%d-%b-%Y")} from {source_url} (linked as "{LINK_TEXT}" from {PAGE_URL})'
    else:
        retrieval = f"downloaded manually {retrieved_at.strftime('%d-%b-%Y')} from {source_url}"
    citation = CITATION.format(
        first=period_of(first_month),
        last=period_of(last_month),
        credit=SOURCE_CREDIT,
        updated=header.updated_on.strftime("%B %d, %Y").replace(" 0", " "),
        retrieval=retrieval,
    )
    basis_counts: dict[str, int] = {}
    for r in processed:
        basis_counts[r["published_at_basis"]] = basis_counts.get(r["published_at_basis"], 0) + 1
    acquisition = {
        "acquisition_method": method,
        "source_url": source_url,
        "final_url": final_url,
        "retrieved_at": retrieved_at.isoformat().replace("+00:00", "Z"),
        "downloaded_at_given": None if manual is None else manual.downloaded_at,
        "local_file_name": None if manual is None else manual.path.name,
        "sha256": sha,
        "bytes": len(xlsx),
        "content_type": content_type,
        "http_status": http_status,
    }
    page_info = None
    if page is not None and page_evidence is not None:
        page_info = {
            "url": PAGE_URL,
            "final_url": page.url,
            "http_status": page.status,
            "sha256": _sha256(page.content),
            "bytes": len(page.content),
            **page_evidence,
        }
    cells_read = {
        "values": f"{PRICES_SHEET}!{VALUE_COL}{FIRST_DATA_ROW}:{VALUE_COL}{interim[-1]['row']}",
        "periods": f"{PRICES_SHEET}!{PERIOD_COL}{FIRST_DATA_ROW}:{PERIOD_COL}{interim[-1]['row']}",
        "series_header": f"{PRICES_SHEET}!C{HEADER_ROW}",
        "unit_header": f"{PRICES_SHEET}!C{UNIT_ROW}",
        "updated_on": f"{PRICES_SHEET}!A4",
        "description": f"{DESCRIPTION_SHEET}!B{header.description_row}",
        "source_credit": f"{DESCRIPTION_SHEET}!T{header.description_row}",
    }
    summary: dict[str, Any] = {
        "run_id": run_id,
        "run_at": run_at.isoformat().replace("+00:00", "Z"),
        "retrieved_on_pkt": retrieved_on.isoformat(),
        "git": git_info(),
        "acquisition": acquisition,
        "page": page_info,
        "source_updated_on": header.updated_on.isoformat(),
        "sheets": sorted(book.sheets),
        "cells_read": cells_read,
        "series_key": SERIES_KEY,
        "series_name": header.series_name,
        "unit": UNIT,
        "rows": len(processed),
        "published_at_basis_counts": basis_counts,
        "checks": report,
        "revisions": revisions,
        "revision_details": revision_details,
        "published_at_basis": list(PUBLISHED_AT_BASES),
        "citation": citation,
        "licence": LICENCE,
        "licence_note": LICENCE_NOTE,
        "raw_snapshot": RAW_SNAPSHOT_NOTE,
        "series_description_verbatim": header.description,
        "source_credit_verbatim": header.source_credit,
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

    # 8. Upload, manifest.
    exit_code = ed.finish_run(
        key="",
        upload=upload,
        stream=STREAM,
        dataset=DATASET,
        local_root=LOCAL_ROOT,
        hf_prefix=HF_PREFIX,
        run_id=run_id,
        run_files=run_files,
        source=f"World Bank Commodity Price Data (The Pink Sheet), monthly workbook {XLSX_NAME} <{source_url}>, Brent only",
        row_count=len(processed),
        date_range=(first_month, month_end(last_month)),
        notes=NOTES,
        extra={
            "acquisition_method": method,
            "acquisition": acquisition,
            "page": None if page_info is None else {k: v for k, v in page_info.items() if k != "final_url"},
            "source_updated_on": header.updated_on.isoformat(),
            "series_key": SERIES_KEY,
            "series_name": header.series_name,
            "unit": UNIT,
            "cells_read": cells_read,
            "coverage": {k: report[k] for k in ("first_month", "last_month", "months_with_value", "months_not_available")},
            "published_at_basis": list(PUBLISHED_AT_BASES),
            "published_at_basis_counts": basis_counts,
            "citation": citation,
            "licence": LICENCE,
            "licence_note": LICENCE_NOTE,
            "raw_snapshot": RAW_SNAPSHOT_NOTE,
            "source_credit_verbatim": header.source_credit,
            "series_description_verbatim": header.description,
            "last_run": {
                k: v for k, v in summary.items() if k not in ("warnings", "checks", "revision_details", "page", "acquisition")
            },
        },
        warnings=warnings,
        script=SCRIPT,
        uploader=upload_to_hf,
        job_log=log,
    )
    log.info("%d months (%s to %s); %d warning(s); exit code %d", len(processed), period_of(first_month), period_of(last_month), len(warnings), exit_code)
    return exit_code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--no-upload", action="store_true", help="stage under data/macro/brent/ only; no HF_TOKEN needed")
    parser.add_argument("--xlsx-file", type=Path, help="manual fallback: a browser-downloaded workbook (no network request)")
    parser.add_argument("--source-url", help=f"manual fallback: the https://{XLSX_HOST}/.../{XLSX_NAME} URL it came from")
    parser.add_argument("--downloaded-at", help="manual fallback: when it was downloaded, ISO 8601 with a UTC offset")
    args = parser.parse_args(argv)
    given = [args.xlsx_file is not None, args.source_url is not None, args.downloaded_at is not None]
    if any(given) and not all(given):
        parser.error("--xlsx-file, --source-url and --downloaded-at go together")
    manual = ManualInput(args.xlsx_file, args.source_url, args.downloaded_at) if all(given) else None
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run(upload=not args.no_upload, manual=manual)


if __name__ == "__main__":
    sys.exit(main())
