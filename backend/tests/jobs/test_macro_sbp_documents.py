"""Tests for backend/jobs/macro_sbp_documents.py.

Offline. No real PDF is read except in the smoke test at the end, which skips
when data/macro/manual/sbp_mps/ is absent. Everything else uses synthetic
lines, synthetic page objects with pdfplumber's method names, and a fake
``read_pdf`` that maps file bytes to synthetic pages.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from jobs import common
from jobs import macro_sbp_documents as sd

TODAY = date(2026, 11, 30)
CFG = dict(sd.DEFAULT_CHUNK_CONFIG)


def L(text: str, page: int = 1, top: float = 100.0, *, bold: bool = False, bullet: bool = False) -> sd.Line:
    return sd.Line(page=page, text=text, top=top, bottom=top + 10.0, x0=72.0, bold=bold, bullet=bullet)


def stack(texts: list[Any], page: int = 1, start: float = 100.0, step: float = 14.0) -> list[sd.Line]:
    """Lines spaced ``step`` apart. A text may be a Line (kept, re-positioned) or
    ``("gap", n)`` to add n points before the next line."""
    out: list[sd.Line] = []
    top = start
    for t in texts:
        if isinstance(t, tuple) and t[0] == "gap":
            top += t[1]
            continue
        if isinstance(t, sd.Line):
            out.append(sd.Line(page, t.text, top, top + 10.0, t.x0, t.bold, t.bullet))
        else:
            out.append(L(t, page, top))
        top += step
    return out


def pages_of(*line_lists: list[sd.Line]) -> list[sd.PageExtract]:
    return [sd.PageExtract(i + 1, lines, " ".join(ln.text for ln in lines), {}) for i, lines in enumerate(line_lists)]


def group(name: str = "MPS-Oct-2026-Eng.pdf", doc_type: str = sd.DOC_TYPE_MPS, sha: str = "a" * 64, aliases: list[str] | None = None) -> sd.Group:
    folder = "statements_press" if doc_type == sd.DOC_TYPE_MPS else "minutes"
    src = sd.SourceFile(folder, name, Path(name), sha, 1, datetime(2026, 11, 1, tzinfo=UTC))
    return sd.Group(sha, doc_type, src, aliases or [])


# --------------------------------------------------------------------------
# Cleaning
# --------------------------------------------------------------------------


def test_clean_text_converts_u2010_removes_pua_bullet_keeps_curly_quotes() -> None:
    raw = "  end‐June ‐532   the MPC’s “view”"
    assert sd.clean_text(raw) == "end-June -532 the MPC’s “view”"


@pytest.mark.parametrize(
    ("obj", "keep"),
    [
        ({"object_type": "char", "matrix": (10, 0, 0, 10, 50, 50)}, True),
        ({"object_type": "char", "matrix": (0, 10, -10, 0, 50, 50)}, False),  # rotated 90 degrees
        ({"object_type": "char", "matrix": (0, -10, 10, 0, 50, 50)}, False),  # rotated 270 degrees
        ({"object_type": "char", "matrix": (-10, 0, 0, -10, 50, 50)}, False),  # rotated 180 degrees
        ({"object_type": "char", "matrix": (9.8, 0.0001, 0, 10, 0, 0)}, True),  # float noise
        ({"object_type": "rect"}, True),
        ({"object_type": "char"}, True),  # no matrix: kept
    ],
)
def test_is_unrotated(obj: dict[str, Any], keep: bool) -> None:
    assert sd.is_unrotated(obj) is keep


class FakePage:
    """The pdfplumber page methods page_lines uses. A "char" here is a word."""

    def __init__(self, chars: list[dict[str, Any]]) -> None:
        self.chars = chars

    def dedupe_chars(self) -> FakePage:
        seen: set[tuple[Any, ...]] = set()
        out = []
        for c in self.chars:
            k = (c["text"], c["x0"], c["top"])
            if k not in seen:
                seen.add(k)
                out.append(c)
        return FakePage(out)

    def filter(self, fn: Any) -> FakePage:
        return FakePage([c for c in self.chars if fn(c)])

    def extract_text(self) -> str:
        return " ".join(c["text"] for c in self.chars)

    def extract_text_lines(self, **_: Any) -> list[dict[str, Any]]:
        rows: dict[float, list[dict[str, Any]]] = {}
        for c in self.chars:
            rows.setdefault(c["top"], []).append(c)
        out = []
        for top in sorted(rows):
            cs = sorted(rows[top], key=lambda c: c["x0"])
            out.append({"text": " ".join(c["text"] for c in cs), "top": top, "bottom": top + 10, "x0": cs[0]["x0"], "chars": cs})
        return out


def ch(text: str, x0: float, top: float, *, bold: bool = False, rotated: bool = False) -> dict[str, Any]:
    return {
        "object_type": "char",
        "text": text,
        "x0": x0,
        "top": top,
        "fontname": "ABCDEF+Cambria-Bold" if bold else "ABCDEF+Cambria",
        "matrix": (0, 10, -10, 0, 0, 0) if rotated else (10, 0, 0, 10, 0, 0),
    }


def test_page_lines_on_a_synthetic_page() -> None:
    page = FakePage(
        [
            ch("Current", 72, 100, bold=True),
            ch("Current", 72, 100, bold=True),  # overprinted bold: removed by dedupe_chars
            ch("Account", 130, 100, bold=True),
            ch("Sep-24", 300, 100, rotated=True),  # rotated chart label: dropped
            ch("deficit", 72, 120),
            ch("‐532", 130, 120),
            ch("", 72, 140),
            ch("The", 90, 140),
            ch("rate", 120, 140),
        ]
    )
    out = sd.page_lines(page, 3)
    assert [ln.text for ln in out.lines] == ["Current Account", "deficit -532", "The rate"]
    assert [ln.bold for ln in out.lines] == [True, False, False]
    assert [ln.bullet for ln in out.lines] == [False, False, True]
    assert all(ln.page == 3 for ln in out.lines)
    assert out.stats == {
        "chars_total": 9,
        "chars_dedupe_dropped": 1,
        "chars_rotated_dropped": 1,
        "u2010_converted": 1,
        "bullets_removed": 1,
    }


def test_repeated_lines_need_two_pages_and_over_30_percent() -> None:
    header = "STATE BANK OF PAKISTAN"
    three = [[L(header), L("only here")], [L(header), L("other")], [L(header), L("third")]]
    assert sd.repeated_lines(three) == {header}
    four = [[L("rare")], [L("rare")], [L("x")], [L("y")], [L("z")], [L("w")], [L("v")]]
    assert sd.repeated_lines(four) == set()  # 2 of 7 pages = 29%
    two = [[L(header), L("title")], [L(header), L("body")]]
    assert sd.repeated_lines(two) == {header}  # a line on one of two pages stays
    assert sd.repeated_lines([[L(header)]]) == set()


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Page 2", True),
        ("2", True),
        ("Page 4 of 5", True),
        ("Minutes of the MPC Meeting held on July 30, 2025 Page 4 of 5", True),
        ("Inflation rose to 12", False),
        ("2. The Committee noted", False),
        ("x" * 101 + " Page 4", False),
    ],
)
def test_is_page_label(text: str, label: bool) -> None:
    assert sd.is_page_label(text) is label


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------


def test_statement_date_from_text_on_two_lines() -> None:
    lines = stack(["MONETARY POLICY COMMITTEE", "STATE BANK OF PAKISTAN", "Monetary Policy Statement", "January 29, 2024", "1. At its meeting today"])
    n, d, _ = sd.find_title_date(lines, sd.DOC_TYPE_MPS)
    assert (n, d) == (4, date(2024, 1, 29))


def test_statement_date_on_the_title_line() -> None:
    lines = stack(["Monetary Policy Statement November 22, 2019", "1. At its meeting on 22nd November 2019"])
    assert sd.find_title_date(lines, sd.DOC_TYPE_MPS)[:2] == (1, date(2019, 11, 22))


def test_date_never_comes_from_the_file_name() -> None:
    lines = stack(["Monetary Policy Statement", "January 29, 2024", "1. The MPC decided to keep the policy rate unchanged at 22 percent."])
    g = group(name="Monetary_Policy_Statement___January_2___2024__English_54_monetary-policy-statement.pdf")
    doc = sd.build_document(g, pages_of(lines), chunk_config=CFG, today=TODAY)
    assert doc.event_date == date(2024, 1, 29)
    assert doc.doc_id == "mps:2024-01-29"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("HELD AT KARACHI ON MONDAY, OCTOBER 26, 2026 AT 11:30 AM", date(2026, 10, 26)),
        ("HELD ON MONDAY, JUNE 10, 2024 AT 09.00 AM", date(2024, 6, 10)),  # 2024 minutes: no "AT KARACHI"
        ("HELD AT KARACHI ON MONDAY, MAY 5 2025 AT 10:00 AM", date(2025, 5, 5)),  # no comma
    ],
)
def test_minutes_date_variants(line: str, expected: date) -> None:
    lines = stack(["MINUTES OF THE MEETING OF THE MONETARY POLICY COMMITTEE (MPC)", line, "P R E S E N T"])
    assert sd.find_title_date(lines, sd.DOC_TYPE_MINUTES)[:2] == (2, expected)


def test_no_parseable_date_fails() -> None:
    with pytest.raises(sd.SbpDocumentsError, match="no 'Monetary Policy Statement <date>'"):
        sd.find_title_date(stack(["Monetary Policy Statement", "1. Text without a date."]), sd.DOC_TYPE_MPS)
    with pytest.raises(sd.SbpDocumentsError):
        sd.build_document(group(), pages_of(stack(["Monetary Policy Statement", "1. Text."])), chunk_config=CFG, today=TODAY)
    with pytest.raises(sd.SbpDocumentsError, match="impossible date"):
        sd.find_title_date(stack(["Monetary Policy Statement February 30, 2026"]), sd.DOC_TYPE_MPS)


def test_future_date_fails_and_wrong_weekday_warns() -> None:
    with pytest.raises(sd.SbpDocumentsError, match="after today"):
        sd.build_document(group(), pages_of(stack(["Monetary Policy Statement December 14, 2026", "1. Text."])), chunk_config=CFG, today=TODAY)
    g = group("MPC-x.pdf", sd.DOC_TYPE_MINUTES)
    lines = stack(["HELD AT KARACHI ON TUESDAY, OCTOBER 26, 2026 AT 11:30 AM", "1. The staff apprised.", "2. More."])
    doc = sd.build_document(g, pages_of(lines), chunk_config=CFG, today=TODAY)
    assert any("TUESDAY" in w and "Monday" in w for w in doc.warnings)  # weekday quoted as written


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("increase the policy rate by 100 bps to 11.50 percent with effect from April 28, 2026.", date(2026, 4, 28)),
        ("from 8.5 percent to 8.0 percent effective from 24th March 2015.", date(2015, 3, 24)),
        ("decrease the policy rate by 50 bps w.e.f. December 16, 2025, in its meeting today.", date(2025, 12, 16)),
        ("cut the policy rate by 200 bps to 13 percent, effective from December 17, 2024.", date(2024, 12, 17)),
    ],
)
def test_effective_date_phrasings(text: str, expected: date) -> None:
    assert [d for d, _ in sd.find_effective_dates(text)] == [expected]


def test_no_effective_date() -> None:
    assert sd.find_effective_dates("decided to keep the policy rate unchanged at 11 percent") == []


# --------------------------------------------------------------------------
# Decisions
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "decision", "rate", "bps", "before", "flags"),
    [
        ("The Monetary Policy Committee (MPC) decided to keep the policy rate unchanged at 10.5 percent in its meeting today.", "unchanged", 10.5, 0, None, ()),
        ("the Monetary Policy Committee (MPC) decided to leave the policy rate unchanged at 13.25 percent.", "unchanged", 13.25, 0, None, ()),
        ("the Monetary Policy Committee (MPC) decided to maintain the policy rate at 22 percent.", "unchanged", 22.0, 0, None, ()),
        ("The Monetary Policy Committee (MPC) decided to keep the policy rate unchanged at 11.5% in its meeting today", "unchanged", 11.5, 0, None, ()),
        ("The Monetary Policy Committee (MPC) unanimously decided to keep the policy rate unchanged at 11.5 percent", "unchanged", 11.5, 0, None, ()),
        ("the Monetary Policy Committee (MPC) decided to increase the policy rate by 50 bps to 12 percent in its meeting today", "increase", 12.0, 50, None, ()),
        ("the Monetary Policy Committee (MPC) decided to cut the policy rate by 100 basis points to 19.5 percent, effective", "decrease", 19.5, -100, None, ()),
        ("the Monetary Policy Committee (MPC) decided to reduce the policy rate by 150 bps to 20.5 percent", "decrease", 20.5, -150, None, ()),
        ("The Central Board of Directors has decided to reduce the SBP policy rate by 50 basis points from 8.5 percent to 8.0 percent effective from 24th March 2015.", "decrease", 8.0, -50, 8.5, ()),
    ],
)
def test_parse_decision(text: str, decision: str, rate: float, bps: int, before: float | None, flags: tuple[str, ...]) -> None:
    d = sd.parse_decision(text)
    assert (d.decision, d.rate_after, d.change_bps, d.rate_before_stated, d.flags) == (decision, rate, bps, before, flags)
    assert d.parse_status == "parsed"
    assert d.decision_body == ("central_board" if "Central Board" in text else "mpc")


def test_decision_without_new_rate_is_flagged_not_computed() -> None:
    d = sd.parse_decision("The Monetary Policy Committee (MPC) decided to decrease the policy rate by 50 bps w.e.f. December 16, 2025, in its meeting today.")
    assert (d.decision, d.change_bps, d.rate_after) == ("decrease", -50, None)
    assert d.flags == ("rate_after_not_stated",)
    assert d.parse_status == "flagged"


def test_unparseable_decision_is_flagged_with_nulls() -> None:
    d = sd.parse_decision("The Committee discussed the outlook and decided to review it later.")
    assert (d.decision, d.rate_after, d.change_bps) == (None, None, None)
    assert d.flags == ("no_decision_sentence",)


def test_stated_rates_that_disagree_with_bps_are_flagged() -> None:
    d = sd.parse_decision("The Central Board decided to reduce the SBP policy rate by 100 basis points from 8.5 percent to 8.0 percent.")
    assert "stated_rates_disagree_with_bps" in d.flags
    assert d.rate_after == 8.0  # as stated, never corrected


# --------------------------------------------------------------------------
# Paragraphs and chunks
# --------------------------------------------------------------------------


def test_numbered_statement_one_chunk_per_paragraph_with_headings() -> None:
    p1 = stack(
        [
            L("MONETARY POLICY COMMITTEE", bold=True),
            L("Monetary Policy Statement", bold=True),
            "October 26, 2026",
            "1. The Monetary Policy Committee (MPC) decided to increase the policy rate by 50 bps to 12 percent,",
            "with effect from October 27, 2026.",
            "2. The Committee noted the following.",
            L("Real Sector", bold=True),
            "3. Activity recovered during the end-",
            "June quarter.",
            "Page 1",
        ]
    )
    p2 = stack([L("MONETARY POLICY COMMITTEE", bold=True), "and continued into July.", L("Inflation", bold=True), "4. Inflation rose.", "Page 2"], page=2)
    doc = sd.build_document(group(), pages_of(p1, p2), chunk_config=CFG, today=TODAY)
    assert [c.text for c in doc.chunks] == [
        "1. The Monetary Policy Committee (MPC) decided to increase the policy rate by 50 bps to 12 percent, with effect from October 27, 2026.",
        "2. The Committee noted the following.",
        "3. Activity recovered during the end-June quarter. and continued into July.",
        "4. Inflation rose.",
    ]
    assert [c.section_heading for c in doc.chunks] == [None, None, "Real Sector", "Inflation"]
    assert [(c.pdf_page, c.pdf_page_end) for c in doc.chunks] == [(1, 1), (1, 1), (1, 2), (2, 2)]
    assert doc.effective_date == date(2026, 10, 27)
    assert doc.report["repeated_lines_removed"] == ["MONETARY POLICY COMMITTEE"]
    assert doc.removed[1][-1] == "Page 1"


def test_number_at_line_start_inside_a_paragraph_does_not_split() -> None:
    lines = stack(["Monetary Policy Statement October 26, 2026", "1. Broad money grew 12.7 percent as of October 9 from 11.4 percent on August", "28. This rise was broad based.", "2. Second."])
    doc = sd.build_document(group(), pages_of(lines), chunk_config=CFG, today=TODAY)
    assert len(doc.chunks) == 2
    assert doc.chunks[0].text.endswith("August 28. This rise was broad based.")
    assert doc.warnings == []  # 28 is far from the expected 2: ordinary text


def test_unnumbered_statement_splits_on_blank_line_gaps() -> None:
    p1 = stack(
        [
            L("STATE BANK OF PAKISTAN", bold=True),
            L("Monetary Policy Statement", bold=True),
            "March 21, 2015",
            ("gap", 16),
            "Indicators moved in a favorable direction.",
            "Inflation continues to fall.",
            ("gap", 16),
            "Remittances were strong and the current",
            "account deficit shrank, with credit at Rs 158.9 billion compared to Rs 298.3 billion",
            "Page 1",
        ],
    )
    p2 = stack(
        [
            L("STATE BANK OF PAKISTAN", bold=True),
            "in the same period of FY14.",
            ("gap", 16),
            "The Central Board of Directors has decided to reduce the SBP policy rate by 50 basis points from",
            "8.5 percent to 8.0 percent effective from 24th March 2015.",
        ],
        page=2,
    )
    doc = sd.build_document(group("MPS-Mar-2015-Eng.pdf"), pages_of(p1, p2), chunk_config=CFG, today=TODAY)
    assert not doc.report["numbered"]
    assert [c.text for c in doc.chunks] == [
        "Indicators moved in a favorable direction. Inflation continues to fall.",
        "Remittances were strong and the current account deficit shrank, with credit at Rs 158.9 billion compared to Rs 298.3 billion in the same period of FY14.",
        "The Central Board of Directors has decided to reduce the SBP policy rate by 50 basis points from 8.5 percent to 8.0 percent effective from 24th March 2015.",
    ]
    assert doc.chunks[1].pdf_page == 1 and doc.chunks[1].pdf_page_end == 2  # crosses the page, no "Page 1" inside
    assert doc.effective_date == date(2015, 3, 24)


def test_minutes_paragraphs_under_headings_and_bullets() -> None:
    lines = stack(
        [
            L("MINUTES OF THE MEETING OF THE MONETARY POLICY COMMITTEE (MPC)", bold=True),
            L("HELD AT KARACHI ON MONDAY, OCTOBER 26, 2026 AT 11:30 AM", bold=True),
            L("P R E S E N T", bold=True),
            "Mr. A Chairperson",
            "Mr. B Deputy Governor",
            L("Review of Current Economic Conditions and Outlook", bold=True),
            "1. The staff apprised the Committee.",
            "2. Discussing the financial account.",
            L("DECISIONS:", bold=True),
            L("The policy rate is increased by 50bps.", bullet=True),
            L("The Monetary Policy Statement is approved.", bullet=True),
            "Classification: Public",
        ]
    )
    footer2 = stack(["3. Continued.", "Classification: Public"], page=2)
    doc = sd.build_document(group("m.pdf", sd.DOC_TYPE_MINUTES), pages_of(lines, footer2), chunk_config=CFG, today=TODAY)
    assert [(c.section_heading, c.text) for c in doc.chunks] == [
        ("P R E S E N T", "Mr. A Chairperson Mr. B Deputy Governor"),
        ("Review of Current Economic Conditions and Outlook", "1. The staff apprised the Committee."),
        ("Review of Current Economic Conditions and Outlook", "2. Discussing the financial account."),
        ("DECISIONS:", "The policy rate is increased by 50bps."),
        ("DECISIONS:", "The Monetary Policy Statement is approved."),
        ("DECISIONS:", "3. Continued."),
    ]


def test_long_paragraph_split_at_sentence_ends_within_max_chars() -> None:
    sentence = "The Committee noted that inflation rose sharply. "
    text = (sentence * 30).strip()
    spans = sd.split_spans(text, 200)
    assert all(e - s <= 200 for s, e in spans)
    assert all(text[s:e].endswith(".") for s, e in spans)
    assert " ".join(text[s:e] for s, e in spans) == text
    word = "x" * 450
    assert [e - s for s, e in sd.split_spans(word, 200)] == [200, 200, 50]


def test_chunk_size_comes_from_config() -> None:
    body = " ".join(f"Sentence number {i} is here." for i in range(40))
    lines = stack(["Monetary Policy Statement October 26, 2026", f"1. {body}", "2. Short."])
    small = sd.build_document(group(), pages_of(lines), chunk_config={**CFG, "max_chars": 300}, today=TODAY)
    large = sd.build_document(group(), pages_of(lines), chunk_config={**CFG, "max_chars": 5000}, today=TODAY)
    assert len(large.chunks) == 2
    assert len(small.chunks) > 3
    assert all(len(c.text) <= 300 for c in small.chunks)
    assert sd.config_hash({**CFG, "max_chars": 300}) != sd.config_hash(CFG)


def test_chunk_rows_fields_and_published_at() -> None:
    lines = stack(["Monetary Policy Statement October 26, 2026", "1. First.", "2. Second."])
    doc = sd.build_document(group(aliases=["PR-26-Oct-2026.pdf"]), pages_of(lines), chunk_config=CFG, today=TODAY)
    rows = sd.chunk_rows(doc, raw_file="raw/x.pdf", run_id="R1", cfg_hash="h", plumber_version="0.11.11")
    assert [r["chunk_id"] for r in rows] == ["aaaaaaaaaaaaaaaa-p001-c000", "aaaaaaaaaaaaaaaa-p001-c001"]
    r = rows[0]
    assert set(r) == set(sd.CHUNK_SCHEMA.names)
    assert r["published_at"] == datetime(2026, 10, 26, 18, 59, 59, tzinfo=UTC)
    assert r["published_at_basis"] == "same_day_announcement_inferred"
    assert (r["doc_id"], r["doc_type"], r["doc_subtype"]) == ("mps:2026-10-26", "mps", "decision_statement")
    assert r["source_file_aliases"] == ["PR-26-Oct-2026.pdf"]
    pa.Table.from_pylist(rows, schema=sd.CHUNK_SCHEMA)  # fits the schema

    m = stack(["HELD AT KARACHI ON MONDAY, OCTOBER 26, 2026 AT 11:30 AM", "1. First.", "2. Second."])
    mdoc = sd.build_document(group("m.pdf", sd.DOC_TYPE_MINUTES, sha="b" * 64), pages_of(m), chunk_config=CFG, today=TODAY)
    mr = sd.chunk_rows(mdoc, raw_file="raw/m.pdf", run_id="R1", cfg_hash="h", plumber_version="0.11.11")[0]
    assert (mr["published_at"], mr["published_at_basis"], mr["doc_id"]) == (None, "unknown", "mpc_minutes:2026-10-26")


# --------------------------------------------------------------------------
# Dedupe and re-runs
# --------------------------------------------------------------------------


def _file(folder: str, name: str, sha: str) -> sd.SourceFile:
    return sd.SourceFile(folder, name, Path(name), sha, 1, datetime(2026, 11, 1, tzinfo=UTC))


def test_dedupe_by_hash_prefers_mps_name() -> None:
    files = [
        _file("statements_press", "Pr-26-Jan-2026.pdf", "s1"),
        _file("statements_press", "MPS-Jan-2026-Eng.pdf", "s1"),
        _file("statements_press", "MPS-Mar-2026-Eng.pdf", "s2"),
        _file("minutes", "MPC-1.pdf", "s3"),
    ]
    groups = {g.sha256: g for g in sd.group_by_hash(files)}
    assert len(groups) == 3
    assert (groups["s1"].source.name, groups["s1"].aliases) == ("MPS-Jan-2026-Eng.pdf", ["Pr-26-Jan-2026.pdf"])
    assert groups["s3"].doc_type == sd.DOC_TYPE_MINUTES
    assert sd.choose_source(["PR-14-Sep-2026.pdf", "b.pdf"]) == "PR-14-Sep-2026.pdf"


def test_same_hash_in_two_folders_fails() -> None:
    with pytest.raises(sd.SbpDocumentsError, match="several folders"):
        sd.group_by_hash([_file("statements_press", "a.pdf", "s1"), _file("minutes", "b.pdf", "s1")])


def _prev(sha: str, name: str, ver: str = sd.EXTRACTOR_VERSION, cfg: str = "c1", doc_id: str = "mps:2026-01-26") -> dict[str, Any]:
    return {
        "file_sha256": sha,
        "source_file": name,
        "source_file_aliases": [],
        "extractor_version": ver,
        "chunk_config_hash": cfg,
        "raw_file": f"raw/{name}",
        "doc_id": doc_id,
        "chunk_id": f"{sha}-0",
    }


def test_plan_skips_known_hash_and_version_and_processes_the_rest() -> None:
    groups = sd.group_by_hash(
        [
            _file("statements_press", "MPS-Jan-2026-Eng.pdf", "s1"),
            _file("statements_press", "Pr-26-Jan-2026.pdf", "s1"),
            _file("statements_press", "MPS-Mar-2026-Eng.pdf", "s2"),
            _file("statements_press", "MPS-Apr-2026-Eng.pdf", "s3"),
        ]
    )
    previous = [_prev("s1", "MPS-Jan-2026-Eng.pdf"), _prev("s2", "MPS-Mar-2026-Eng.pdf", ver="0")]
    plan = sd.plan_run(groups, previous, extractor_version=sd.EXTRACTOR_VERSION, cfg_hash="c1")
    assert [g.sha256 for g in plan.skip] == ["s1"]
    assert sorted(g.sha256 for g in plan.process) == ["s2", "s3"]
    assert plan.replaced == ["s2"]  # older extractor version: rows replaced
    assert [r["file_sha256"] for r in plan.kept_rows] == ["s1"]
    assert plan.kept_rows[0]["source_file_aliases"] == ["Pr-26-Jan-2026.pdf"]  # names follow the folder
    assert plan.raw_files == {"s1": "raw/MPS-Jan-2026-Eng.pdf", "s2": "raw/MPS-Mar-2026-Eng.pdf"}

    other_cfg = sd.plan_run(groups, previous, extractor_version=sd.EXTRACTOR_VERSION, cfg_hash="c2")
    assert sorted(g.sha256 for g in other_cfg.process) == ["s1", "s2", "s3"]  # chunk config changed


def test_plan_new_version_of_same_name_keeps_old_rows() -> None:
    groups = sd.group_by_hash([_file("statements_press", "MPS-Oct-2026-Eng.pdf", "new")])
    previous = [_prev("old", "MPS-Oct-2026-Eng.pdf", doc_id="mps:2026-10-26")]
    plan = sd.plan_run(groups, previous, extractor_version=sd.EXTRACTOR_VERSION, cfg_hash="c1")
    assert [g.sha256 for g in plan.process] == ["new"]
    assert [r["file_sha256"] for r in plan.kept_rows] == ["old"]
    assert plan.off_disk == ["old"]
    assert plan.new_versions == [{"file": "MPS-Oct-2026-Eng.pdf", "old_sha256": "old", "new_sha256": "new"}]


# --------------------------------------------------------------------------
# Policy-rate comparison (read-only, synthetic series)
# --------------------------------------------------------------------------


def _series() -> sd.RateSeries:
    rows = [
        {"series_role": "reverse_repo_ceiling", "observation_date": date(2015, 1, 26), "value": 8.5},
        {"series_role": "reverse_repo_ceiling", "observation_date": date(2015, 3, 24), "value": 8.0},
        {"series_role": "policy_target", "observation_date": date(2015, 5, 25), "value": 6.5},
        {"series_role": "policy_target", "observation_date": date(2026, 4, 28), "value": 11.5},
        {"series_role": "policy_target", "observation_date": date(2026, 6, 1), "value": 11.0},  # no statement explains it
        {"series_role": "policy_target", "observation_date": date(2026, 7, 1), "value": 11.5},
        {"series_role": "policy_target", "observation_date": date(2026, 10, 26), "value": 12.0},  # on the meeting day
    ]
    return sd.RateSeries.from_rows(rows)


def _decision(event: date, decision: str | None, rate: float | None, bps: int | None, eff: date | None = None) -> dict[str, Any]:
    return {
        "doc_id": f"mps:{event}",
        "source_file": f"{event}.pdf",
        "event_date": event,
        "effective_date": eff,
        "decision": decision,
        "rate_after": rate,
        "change_bps": bps,
        "parse_flags": [] if decision else ["no_decision_sentence"],
    }


def test_compare_finds_date_value_and_unexplained_changes() -> None:
    decisions = [
        _decision(date(2015, 3, 21), "decrease", 8.0, -50, date(2015, 3, 24)),  # reverse repo era: matches
        _decision(date(2026, 4, 27), "increase", 11.5, 100, date(2026, 4, 28)),  # matches (from 6.5? see below)
        _decision(date(2026, 6, 15), "unchanged", 11.5, 0),  # series says 11.0: value mismatch
        _decision(date(2026, 7, 27), "unchanged", 11.5, 0),
        _decision(date(2026, 9, 14), "unchanged", 11.5, 0),
        _decision(date(2026, 10, 26), "increase", 12.0, 50, date(2026, 10, 27)),  # series row on the 26th: date mismatch
        _decision(date(2026, 11, 20), None, None, None),  # unparsed: not compared
    ]
    out = sd.compare_with_policy_rate(decisions, _series())
    kinds = {(m["doc_id"], m["kind"]) for m in out["mismatches"]}
    assert ("mps:2015-03-21", "date") not in kinds and ("mps:2015-03-21", "value") not in kinds
    assert ("mps:2026-10-26", "date") in kinds
    assert ("mps:2026-10-26", "value") not in kinds  # value 12 and +50 bps agree
    assert ("mps:2026-06-15", "value") in kinds
    assert ("mps:2026-04-27", "value") in kinds  # series moved 6.5 -> 11.5 = 500 bps, statement says 100
    assert [n["doc_id"] for n in out["not_compared"]] == ["mps:2026-11-20"]
    assert {u["date"] for u in out["unexplained_series_changes"]} == {"2026-06-01", "2026-07-01"}
    assert out["compared"] == 6


def test_compare_without_effective_date_uses_next_day_and_notes_it() -> None:
    rows = [
        {"series_role": "policy_target", "observation_date": date(2025, 5, 6), "value": 11.0},
        {"series_role": "policy_target", "observation_date": date(2025, 12, 16), "value": 10.5},
    ]
    out = sd.compare_with_policy_rate([_decision(date(2025, 12, 15), "decrease", None, -50)], sd.RateSeries.from_rows(rows))
    assert out["mismatches"] == []
    assert out["notes"][0]["doc_id"] == "mps:2025-12-15"


# --------------------------------------------------------------------------
# Whole run on fake files (read_pdf replaced)
# --------------------------------------------------------------------------

OCT = stack(
    [
        L("Monetary Policy Statement", bold=True),
        "October 26, 2026",
        "1. The Monetary Policy Committee (MPC) decided to increase the policy rate by 50 bps to 12 percent, with effect from October 27, 2026.",
        "2. The Committee noted the developments.",
    ]
)
SEP = stack(
    [
        "Monetary Policy Statement September 14, 2026",
        "1. The Monetary Policy Committee (MPC) decided to keep the policy rate unchanged at 11.5% in its meeting today.",
        "2. More.",
    ]
)
SEP_V2 = stack(
    [
        "Monetary Policy Statement September 15, 2026",
        "1. The Monetary Policy Committee (MPC) decided to keep the policy rate unchanged at 11.5% in its meeting today.",
        "2. Corrected.",
    ]
)
MIN = stack(
    [
        "HELD AT KARACHI ON MONDAY, OCTOBER 26, 2026 AT 11:30 AM",
        L("Review", bold=True),
        "1. The staff apprised.",
        "2. Discussed.",
    ]
)
FAKE: dict[bytes, list[sd.Line]] = {b"%PDF oct": OCT, b"%PDF sep": SEP, b"%PDF sep v2": SEP_V2, b"%PDF min": MIN}


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    manual = tmp_path / "data" / "macro" / "manual" / "sbp_mps"
    (manual / "statements_press").mkdir(parents=True)
    (manual / "minutes").mkdir()
    (manual / "slides").mkdir()
    (manual / "statements_press" / "MPS-Oct-2026-Eng.pdf").write_bytes(b"%PDF oct")
    (manual / "statements_press" / "PR-26-Oct-2026.pdf").write_bytes(b"%PDF oct")
    (manual / "statements_press" / "MPS-Sep-2026-Eng.pdf").write_bytes(b"%PDF sep")
    (manual / "statements_press" / "MPS-Jan-2015-Eng.pdf").write_bytes(b"%PDF deferred")
    (manual / "minutes" / "MPC-Oct-26-2026.pdf").write_bytes(b"%PDF min")
    (manual / "slides" / "deck.pdf").write_bytes(b"%PDF slides")
    (manual / sd.DOWNLOAD_LOG).write_text("doc_type,decision_or_period_date,file_name,source_url,downloaded_on,notes\n")
    rate = tmp_path / "data" / "macro" / "policy_rate" / "processed" / "policy_rate.parquet"
    rate.parent.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {"series_role": "policy_target", "observation_date": date(2026, 4, 28), "value": 11.5},
                {"series_role": "policy_target", "observation_date": date(2026, 10, 26), "value": 12.0},
            ]
        ),
        rate,
    )

    def fake_read(data: bytes) -> list[sd.PageExtract]:
        return pages_of(FAKE[data])

    def clean_git() -> dict[str, Any]:
        return {"commit": "0" * 40, "dirty": False}

    monkeypatch.setattr(sd, "read_pdf", fake_read)
    monkeypatch.setattr(sd, "MANUAL_ROOT", manual)
    monkeypatch.setattr(sd, "LOCAL_ROOT", tmp_path / "data" / "macro" / "sbp_documents")
    monkeypatch.setattr(sd, "POLICY_RATE_PATH", rate)
    monkeypatch.setattr(sd, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(common, "git_info", clean_git)
    monkeypatch.setattr(sd, "git_info", clean_git)
    monkeypatch.setattr(sd, "upload_to_hf", lambda *a, **k: pytest.fail("upload attempted"))
    monkeypatch.setattr(sd, "hf_download", lambda *a, **k: pytest.fail("HF read attempted"))
    monkeypatch.setattr(sd, "_now", lambda: datetime(2026, 11, 30, 6, 0, tzinfo=UTC))
    return {"manual": manual, "root": tmp_path / "data" / "macro" / "sbp_documents", "manifests": tmp_path / "manifests"}


def _run_log(root: Path) -> dict[str, Any]:
    logs = sorted(root.glob("runs/*/run-*.json"))
    return json.loads(logs[-1].read_text(encoding="utf-8"))


def test_run_end_to_end_then_rerun_skips_then_new_version(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = env["root"]
    assert sd.run(upload=False, source_url_statements="https://example.org/mps") == 0

    chunks = pq.read_table(root / sd.CHUNKS_REL).to_pylist()
    assert {r["doc_id"] for r in chunks} == {"mps:2026-10-26", "mps:2026-09-14", "mpc_minutes:2026-10-26"}
    oct_rows = [r for r in chunks if r["doc_id"] == "mps:2026-10-26"]
    assert {r["source_file"] for r in oct_rows} == {"MPS-Oct-2026-Eng.pdf"}
    assert oct_rows[0]["source_file_aliases"] == ["PR-26-Oct-2026.pdf"]
    raw = sorted(p.name for p in (root / "raw").rglob("*.pdf"))
    assert raw == ["20261130T060000Z_MPC-Oct-26-2026.pdf", "20261130T060000Z_MPS-Oct-2026-Eng.pdf", "20261130T060000Z_MPS-Sep-2026-Eng.pdf"]
    assert (root / "raw" / "fetch_date=2026-11-30" / "20261130T060000Z_MPS-Oct-2026-Eng.pdf").read_bytes() == b"%PDF oct"

    decisions = pq.read_table(root / sd.DECISIONS_REL).to_pylist()
    assert [(d["doc_id"], d["decision"], d["rate_after"], d["change_bps"]) for d in decisions] == [
        ("mps:2026-09-14", "unchanged", 11.5, 0),
        ("mps:2026-10-26", "increase", 12.0, 50),
    ]
    log1 = _run_log(root)
    assert log1["scope"]["out_of_scope_for_this_run"] == {"slides": 1}
    assert [d["file"] for d in log1["scope"]["deferred"]] == ["statements_press/MPS-Jan-2015-Eng.pdf"]
    mismatches = log1["policy_rate_comparison"]["mismatches"]
    assert [(m["doc_id"], m["kind"]) for m in mismatches] == [("mps:2026-10-26", "date")]
    manifest = json.loads((env["manifests"] / "macro_sbp_documents.json").read_text(encoding="utf-8"))
    assert manifest["extra"]["source_url_statements"] == "https://example.org/mps"
    assert manifest["extra"]["source_url_minutes"] is None
    assert manifest["fetch_mode"] == "append_only_snapshot"

    # Second run: nothing changed, nothing reprocessed, rows identical.
    monkeypatch.setattr(sd, "_now", lambda: datetime(2026, 11, 30, 7, 0, tzinfo=UTC))
    assert sd.run(upload=False) == 0
    log2 = _run_log(root)
    assert log2["documents"]["processed"] == []
    assert len(log2["documents"]["skipped_unchanged"]) == 3
    assert pq.read_table(root / sd.CHUNKS_REL).to_pylist() == chunks
    assert not list((root / "interim").rglob("pages-20261130T070000Z.parquet"))

    # Third run: same file name, new bytes. Old rows kept, new document added.
    (env["manual"] / "statements_press" / "MPS-Sep-2026-Eng.pdf").write_bytes(b"%PDF sep v2")
    monkeypatch.setattr(sd, "_now", lambda: datetime(2026, 11, 30, 8, 0, tzinfo=UTC))
    assert sd.run(upload=False) == 0
    log3 = _run_log(root)
    assert log3["documents"]["processed"] == ["MPS-Sep-2026-Eng.pdf"]
    assert log3["documents"]["new_versions"][0]["file"] == "MPS-Sep-2026-Eng.pdf"
    ids = {r["doc_id"] for r in pq.read_table(root / sd.CHUNKS_REL).to_pylist()}
    assert {"mps:2026-09-14", "mps:2026-09-15"} <= ids


def test_run_stops_before_writing_on_a_document_without_a_date(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    FAKE[b"%PDF nodate"] = stack(["Monetary Policy Statement", "1. No date here.", "2. Nor here."])
    (env["manual"] / "statements_press" / "MPS-Bad.pdf").write_bytes(b"%PDF nodate")
    assert sd.run(upload=False) == 1
    assert not env["root"].exists()


# --------------------------------------------------------------------------
# Smoke test on the real folder
# --------------------------------------------------------------------------

REAL_ROOT = Path(__file__).resolve().parents[3] / "data" / "macro" / "manual" / "sbp_mps"


@pytest.mark.skipif(not REAL_ROOT.is_dir(), reason="data/macro/manual/sbp_mps/ not present")
def test_smoke_real_folder_builds_every_in_scope_document() -> None:
    scan = sd.scan_folders(REAL_ROOT)
    groups = sd.group_by_hash(scan.files)
    assert groups
    for g in groups:
        doc = sd.build_document(g, sd.read_pdf(g.source.path.read_bytes()), chunk_config=CFG, today=date.today())
        assert doc.chunks, g.source.name
        assert all(1 <= c.pdf_page <= c.pdf_page_end <= len(doc.pages) for c in doc.chunks)
