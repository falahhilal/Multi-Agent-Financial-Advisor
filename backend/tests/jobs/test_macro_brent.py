"""Tests for backend/jobs/macro_brent.py.

Offline only: every HTTP request goes to a fake ``_fetch_once``, and no real
workbook is used. Workbooks are built in memory with ``zipfile``, shaped like
CMO-Historical-Data-Monthly.xlsx updated 2026-11-03: ``Monthly Prices`` with
A1/A2/A4 text, headers in rows 5-6 (B average, C Brent, D Dubai), periods
``1960M01``... in column A from row 7 as shared strings and numbers in C;
``Monthly Indices`` A4; ``Description`` with the Brent row at B8/T8 and an
"Updated as of" cell in column A.
"""

from __future__ import annotations

import io
import json
import logging
import math
import re
import shutil
import ssl
import sys
import urllib.error
import urllib.parse
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from jobs import common
from jobs import macro_brent as bt

TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 6, 0, 0, tzinfo=UTC)
UPDATED = "Updated on November 03, 2026"
PAGE_HOST = "www.worldbank.org"
PAGE_PATH = "/en/research/commodity-markets"
XLSX_PATH = "/en/doc/abc123-0050012025/related/CMO-Historical-Data-Monthly.xlsx"
XLSX_URL = f"https://thedocs.worldbank.org{XLSX_PATH}"
T8 = bt.REVIEWED_SOURCE_CREDIT

# --------------------------------------------------------------------------
# Synthetic workbook
# --------------------------------------------------------------------------


class Inline(str):
    """An inlineStr cell."""


class Formula:
    def __init__(self, value: float) -> None:
        self.value = value


class Err(str):
    """An error cell."""


class Rich:
    def __init__(self, *runs: str) -> None:
        self.runs = runs


class StrFormula(str):
    """A formula cell with a string result (t="str")."""


def periods(first: str = "1960M01", last: str = "2026M10") -> list[str]:
    a, b = bt.month_start(first), bt.month_start(last)
    return [bt.period_of(bt.add_months(a, k)) for k in range(bt.month_index(b) - bt.month_index(a) + 1)]


def value_for(i: int) -> float:
    return round(50 + 10 * math.sin(i / 12), 1)


def _col_index(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + ord(ch) - 64
    return n


class Book:
    def __init__(self) -> None:
        self.prices: dict[str, Any] = {
            "A1": bt.EXPECTED_A1,
            "A2": bt.EXPECTED_A2,
            "A4": UPDATED,
            "B5": "Crude oil, average",
            "C5": "Crude oil, Brent",
            "D5": "Crude oil, Dubai",
            "B6": "($/bbl)",
            "C6": "($/bbl)",
            "D6": "($/bbl)",
        }
        self.set_months(periods())
        self.indices: dict[str, Any] = {"A4": UPDATED}
        self.description: dict[str, Any] = {
            "A1": "World Bank Commodity Price Data (The Pink Sheet)",
            "A2": "Series Description",
            "B7": "Crude oil, average spot price of Brent, Dubai and West Texas  Intermediate, equally weighed",
            "T7": "World Bank.",
            "B8": bt.REVIEWED_DESCRIPTION,
            "T8": T8,
            "A135": "Updated as of: November 3, 2026",
        }
        self.sheet_order = ["Monthly Prices", "Monthly Indices", "Description"]
        self.targets: dict[str, str] = {}
        self.shared_part = True
        self.extra_parts: dict[str, bytes] = {}
        self.dtd_in: str | None = None

    def set_months(self, months: list[str], values: list[Any] | None = None) -> None:
        for ref in [r for r in self.prices if int(re.sub(r"[A-Z]", "", r)) >= 7]:
            del self.prices[ref]
        for i, p in enumerate(months):
            row = 7 + i
            v = value_for(i) if values is None else values[i]
            self.prices[f"A{row}"] = p
            self.prices[f"B{row}"] = v
            self.prices[f"C{row}"] = v
            self.prices[f"D{row}"] = "…"

    def row_of(self, period: str) -> int:
        return next(int(r[1:]) for r, v in self.prices.items() if r.startswith("A") and v == period)

    def bytes(self) -> bytes:
        shared: list[str] = []

        def sidx(text: str) -> int:
            if text not in shared:
                shared.append(text)
            return shared.index(text)

        def cell(ref: str, v: Any) -> str:
            if v is None:
                return ""
            if isinstance(v, Inline):
                return f'<c r="{ref}" t="inlineStr"><is><t>{_esc(v)}</t></is></c>'
            if isinstance(v, Err):
                return f'<c r="{ref}" t="e"><v>{_esc(v)}</v></c>'
            if isinstance(v, StrFormula):
                return f'<c r="{ref}" t="str"><f>X1</f><v>{_esc(v)}</v></c>'
            if isinstance(v, Formula):
                return f'<c r="{ref}"><f>B{ref[1:]}</f><v>{v.value}</v></c>'
            if isinstance(v, Rich):
                if not self.shared_part:
                    raise AssertionError("rich text needs the shared strings part")
                key = "\x00".join(v.runs)
                runs = "".join(f"<r><t>{_esc(r)}</t></r>" for r in v.runs)
                if key not in shared:
                    shared.append(key)
                    rich[key] = runs
                return f'<c r="{ref}" t="s"><v>{shared.index(key)}</v></c>'
            if isinstance(v, str):
                if not self.shared_part:
                    return f'<c r="{ref}" t="inlineStr"><is><t>{_esc(v)}</t></is></c>'
                return f'<c r="{ref}" t="s"><v>{sidx(v)}</v></c>'
            return f'<c r="{ref}"><v>{v!r}</v></c>'

        rich: dict[str, str] = {}

        def sheet(cells: dict[str, Any]) -> bytes:
            rows: dict[int, list[tuple[str, Any]]] = {}
            for ref, v in cells.items():
                m = re.match(r"([A-Z]+)(\d+)$", ref)
                assert m
                rows.setdefault(int(m.group(2)), []).append((ref, v))
            body = "".join(
                f'<row r="{r}">' + "".join(cell(ref, v) for ref, v in sorted(cs, key=lambda x: _col_index(re.sub(r"\d", "", x[0])))) + "</row>"
                for r, cs in sorted(rows.items())
            )
            return (f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{NS_M}"><sheetData>{body}</sheetData></worksheet>').encode()

        contents = {"Monthly Prices": self.prices, "Monthly Indices": self.indices, "Description": self.description}
        parts: dict[str, bytes] = {}
        sheets_xml, rels_xml = [], []
        for i, name in enumerate(self.sheet_order, start=1):
            target = self.targets.get(name, f"worksheets/sheet{i}.xml")
            sheets_xml.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            rels_xml.append(f'<Relationship Id="rId{i}" Type="{REL_WS}" Target="{target}"/>')
            if not target.startswith(("/", "\\")) and ".." not in target:
                parts["xl/" + target] = sheet(contents[name])
        if self.shared_part:
            rels_xml.append(f'<Relationship Id="rId99" Type="{REL_SS}" Target="sharedStrings.xml"/>')
        rels_xml.append('<Relationship Id="rId98" Type="x/customXml" Target="../customXml/item1.xml"/>')
        parts["xl/workbook.xml"] = (
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{NS_M}" xmlns:r="{NS_R}"><sheets>'
            + "".join(sheets_xml)
            + "</sheets></workbook>"
        ).encode()
        parts["xl/_rels/workbook.xml.rels"] = (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{NS_PR}">' + "".join(rels_xml) + "</Relationships>"
        ).encode()
        if self.shared_part:
            items = "".join(f"<si>{rich[s]}</si>" if s in rich else f"<si><t>{_esc(s)}</t></si>" for s in shared)
            parts["xl/sharedStrings.xml"] = (
                f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{NS_M}" count="{len(shared)}">{items}</sst>'
            ).encode()
        parts.update(self.extra_parts)
        if self.dtd_in is not None:
            parts[self.dtd_in] = parts[self.dtd_in].replace(b"?>", b'?><!DOCTYPE x [<!ENTITY a "b">]>', 1)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in parts.items():  # fixed timestamps: same book, same bytes
                z.writestr(zipfile.ZipInfo(name, date_time=(2026, 11, 3, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
        return buf.getvalue()


NS_M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PR = "http://schemas.openxmlformats.org/package/2006/relationships"
REL_WS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
REL_SS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def page_html(*links: tuple[str, str]) -> bytes:
    anchors = "".join(f'<li><a class="x" href="{h}">{t}</a></li>' for h, t in links)
    return f"<html><body><ul><li><a href='/en/other'>Other</a></li>{anchors}</ul></body></html>".encode()


# --------------------------------------------------------------------------
# Fake web
# --------------------------------------------------------------------------


class FakeWeb:
    def __init__(self) -> None:
        self.book = Book()
        self.page = page_html((XLSX_URL, "Monthly prices"))
        self.xlsx: bytes | None = None
        self.content_type = bt.XLSX_CONTENT_TYPE
        self.tls_fail_host: str | None = None
        self.requests: list[str] = []
        self.offline = False

    def xlsx_bytes(self) -> bytes:
        return self.book.bytes() if self.xlsx is None else self.xlsx

    def __call__(self, url: str, headers: Any, timeout: float, body: bytes | None = None) -> common.HttpResponse:
        if self.offline:
            raise AssertionError(f"no request expected, got {url}")
        parts = urllib.parse.urlsplit(url)
        if parts.netloc == self.tls_fail_host:
            raise urllib.error.URLError(
                ssl.SSLCertVerificationError(
                    1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1032)"
                )
            )
        if parts.path == "/robots.txt":
            return common.HttpResponse(url, 404, {}, b"")
        self.requests.append(url)
        if (parts.netloc, parts.path) == (PAGE_HOST, PAGE_PATH):
            return common.HttpResponse(url, 200, {"content-type": "text/html; charset=utf-8"}, self.page)
        if (parts.netloc, parts.path) == ("thedocs.worldbank.org", XLSX_PATH):
            return common.HttpResponse(url, 200, {"content-type": self.content_type}, self.xlsx_bytes())
        return common.HttpResponse(url, 404, {}, b"not found")


@pytest.fixture(autouse=True)
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeWeb:
    web = FakeWeb()
    monkeypatch.setattr(common, "_fetch_once", web)  # no real network, ever
    monkeypatch.setattr(common, "_robots_cache", {})
    monkeypatch.setattr(common, "_wait_for_host", lambda host, interval: None)
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    monkeypatch.setattr(common, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(common, "ENV_FILE", tmp_path / "no.env")
    monkeypatch.setattr(bt, "LOCAL_ROOT", tmp_path / "data" / "macro" / "brent")
    monkeypatch.setattr(bt, "_today", lambda: TODAY)
    monkeypatch.setattr(bt, "_now", lambda: NOW)
    clean_git = lambda: {"commit": "0" * 40, "dirty": False}
    monkeypatch.setattr(common, "git_info", clean_git)
    monkeypatch.setattr(bt, "git_info", clean_git)

    def no_upload(*a: Any, **k: Any) -> str:
        raise AssertionError("upload_to_hf must not be called")

    monkeypatch.setattr(bt, "upload_to_hf", no_upload)
    monkeypatch.setattr(bt, "hf_download", lambda *a, **k: None)
    return web


def root(tmp_path: Path) -> Path:
    return tmp_path / "data" / "macro" / "brent"


def manifest(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "manifests" / "macro_brent.json").read_text("utf-8"))


def processed(tmp_path: Path) -> dict[str, dict[str, Any]]:
    return {r["period"]: r for r in pq.read_table(root(tmp_path) / bt.PROCESSED_REL).to_pylist()}


def run_log(tmp_path: Path) -> dict[str, Any]:
    return json.loads(next((root(tmp_path) / "runs").rglob("run-*.json")).read_text("utf-8"))


def warnings_text(tmp_path: Path) -> str:
    return "\n".join(manifest(tmp_path)["warnings"])


def clear_run_files(tmp_path: Path) -> None:
    for sub in ("raw", "interim", "runs"):
        shutil.rmtree(root(tmp_path) / sub)


def eod_pkt_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 18, 59, 59, tzinfo=UTC)  # 23:59:59 PKT


def run_fails(caplog: pytest.LogCaptureFixture, match: str) -> None:
    assert bt.run(upload=False) == 1
    assert match in caplog.text, caplog.text


# --------------------------------------------------------------------------
# Happy path
# --------------------------------------------------------------------------


def test_run_fetched_no_upload(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    assert bt.run(upload=False) == 0
    assert env.requests == [f"https://{PAGE_HOST}{PAGE_PATH}", XLSX_URL]

    raw = root(tmp_path) / "raw" / "fetch_date=2026-11-30"
    xlsx = env.xlsx_bytes()
    assert (raw / "20261130T060000Z_commodity-markets.html").read_bytes() == env.page
    assert (raw / "20261130T060000Z_CMO-Historical-Data-Monthly.xlsx").read_bytes() == xlsx

    rows = processed(tmp_path)
    assert len(rows) == 802 and min(rows) == "1960M01" and max(rows) == "2026M10"
    oct26 = rows["2026M10"]
    assert oct26["value"] == value_for(801) and oct26["series_key"] == "pinksheet_crude_brent"
    assert oct26["series_name"] == "Crude oil, Brent" and oct26["unit"] == "$/bbl"
    assert oct26["observation_month"] == date(2026, 10, 1)
    assert oct26["published_at"] == eod_pkt_utc(date(2026, 11, 10)) == oct26["published_at_rule"]
    assert oct26["published_at_basis"] == "pinksheet_m_plus_1_day10"
    assert oct26["first_seen_after_initial_run"] is False and oct26["first_seen_run_id"] == "20261130T060000Z"
    assert oct26["first_seen_at"] == NOW and oct26["retrieved_at"] == NOW
    assert oct26["source_updated_on"] == date(2026, 11, 3)
    assert oct26["source_cell"] == "Monthly Prices!C808" and oct26["source_url"] == XLSX_URL
    assert oct26["acquisition_method"] == "fetched"
    assert oct26["source_sha256"] == bt._sha256(xlsx)
    assert rows["1960M12"]["published_at"] == eod_pkt_utc(date(1961, 1, 10))

    interim = pq.read_table(next((root(tmp_path) / "interim").rglob("*.parquet"))).to_pylist()
    assert len(interim) == 802
    assert interim[0] == {
        "row": 7, "period_text": "1960M01", "cell_ref": "C7", "cell_type": "n", "value_text": repr(value_for(0)),
        "formula": False, "raw_file": "raw/fetch_date=2026-11-30/20261130T060000Z_CMO-Historical-Data-Monthly.xlsx",
        "run_id": "20261130T060000Z",
        "fetch_date": "2026-11-30",
    }

    m = manifest(tmp_path)
    assert m["id"] == "macro_brent" and m["script"] == "backend/jobs/macro_brent.py"
    assert m["fetch_mode"] == "append_only_snapshot" and m["hf_path"] is None
    assert m["row_count"] == 802 and m["date_range"] == {"min": "1960-01-01", "max": "2026-10-31"}
    assert m["warnings"] == []
    x = m["extra"]
    assert x["acquisition_method"] == "fetched"
    assert x["acquisition"]["sha256"] == bt._sha256(xlsx) and x["acquisition"]["bytes"] == len(xlsx)
    assert x["acquisition"]["content_type"] == bt.XLSX_CONTENT_TYPE
    assert x["page"]["link_text"] == ["Monthly prices"]
    assert x["page"]["matched_anchor"] == f'<a class="x" href="{XLSX_URL}">Monthly prices</a>'
    assert x["citation"] == (
        'The World Bank: World Bank Commodity Price Data (The Pink Sheet), monthly prices, "Crude oil, Brent" '
        "($/bbl), 1960M01 to 2026M10: Bloomberg Finance L.P.; Energy Intelligence Group (EIG); Organization "
        "of Petroleum Exporting Countries (OPEC); World Bank. Updated on November 3, 2026; retrieved "
        f'30-Nov-2026 from {XLSX_URL} (linked as "Monthly prices" from '
        "https://www.worldbank.org/en/research/commodity-markets). Licence: CC BY 4.0."
    )
    assert x["source_credit_verbatim"] == T8  # repeated "Finance L.P." kept verbatim
    assert x["series_description_verbatim"] == "Crude oil, UK Brent 38` API."
    assert x["licence"].startswith("Creative Commons Attribution 4.0") and "commodity-markets" in x["licence"]
    assert "no licence text" in x["licence_note"]
    assert x["raw_snapshot"].startswith("The raw snapshot is the whole CMO-Historical-Data-Monthly.xlsx workbook")
    assert x["cells_read"]["values"] == "Monthly Prices!C7:C808"
    assert x["cells_read"]["source_credit"] == "Description!T8"
    assert x["published_at_basis_counts"] == {"pinksheet_m_plus_1_day10": 802}
    assert x["last_run"]["revisions"] == {"previous": None}
    assert run_log(tmp_path)["acquisition"]["final_url"] == XLSX_URL
    assert caplog.records[-1].getMessage().endswith("; 0 warning(s); exit code 0")


def test_upload_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, list[str]]] = []

    def fake_upload(local: Any, path_in_repo: str, stream: str, **kw: Any) -> str:
        common.check_hf_path(path_in_repo, stream)
        local = Path(local)
        names = sorted(p.relative_to(local).as_posix() for p in local.rglob("*") if p.is_file()) if local.is_dir() else [local.name]
        calls.append((path_in_repo, names))
        return "rev1"

    monkeypatch.setattr(bt, "upload_to_hf", fake_upload)
    assert bt.run(upload=True) == 0
    assert [c[0] for c in calls] == ["macro/brent/", "macro/brent/manifest.json"]
    assert calls[0][1] == [
        "interim/fetch_date=2026-11-30/observations-20261130T060000Z.parquet",
        "processed/brent.parquet",
        "raw/fetch_date=2026-11-30/20261130T060000Z_CMO-Historical-Data-Monthly.xlsx",
        "raw/fetch_date=2026-11-30/20261130T060000Z_commodity-markets.html",
        "runs/fetch_date=2026-11-30/run-20261130T060000Z.json",
    ]
    assert manifest(tmp_path)["hf_revision"] == "rev1"


# --------------------------------------------------------------------------
# Manual download fallback
# --------------------------------------------------------------------------


def _manual(tmp_path: Path, env: FakeWeb, url: str = XLSX_URL, at: str = "2026-11-29T10:15:00+05:00") -> bt.ManualInput:
    f = tmp_path / "downloads" / "CMO-Historical-Data-Monthly (1).xlsx"
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(env.xlsx_bytes())
    return bt.ManualInput(f, url, at)


def test_manual_mode(tmp_path: Path, env: FakeWeb) -> None:
    manual = _manual(tmp_path, env)
    env.offline = True  # any request fails the test
    assert bt.run(upload=False, manual=manual) == 0
    raw = sorted(p.name for p in (root(tmp_path) / "raw").rglob("*"))
    assert raw == ["20261130T060000Z_CMO-Historical-Data-Monthly.xlsx", "fetch_date=2026-11-30"]
    downloaded = datetime(2026, 11, 29, 5, 15, tzinfo=UTC)
    r = processed(tmp_path)["2026M10"]
    assert r["acquisition_method"] == "manual_download"
    assert r["retrieved_at"] == downloaded and r["first_seen_at"] == downloaded
    m = manifest(tmp_path)
    a = m["extra"]["acquisition"]
    assert m["extra"]["acquisition_method"] == "manual_download" and m["extra"]["page"] is None
    assert a["downloaded_at_given"] == "2026-11-29T10:15:00+05:00" and a["retrieved_at"] == "2026-11-29T05:15:00Z"
    assert a["local_file_name"] == "CMO-Historical-Data-Monthly (1).xlsx"  # name only, no local path
    assert a["sha256"] == bt._sha256(manual.path.read_bytes()) and a["bytes"] == manual.path.stat().st_size
    assert a["http_status"] is None and a["final_url"] is None
    assert str(tmp_path) not in json.dumps(m)
    assert f"; downloaded manually 29-Nov-2026 from {XLSX_URL}. Licence: CC BY 4.0." in m["extra"]["citation"]
    assert run_log(tmp_path)["acquisition"]["acquisition_method"] == "manual_download"


@pytest.mark.parametrize(
    ("url", "match"),
    [
        (XLSX_URL.replace("https:", "http:"), "is not https"),
        ("https://www.worldbank.org" + XLSX_PATH, "is not thedocs.worldbank.org"),
        ("https://thedocs.worldbank.org.evil.example" + XLSX_PATH, "is not thedocs.worldbank.org"),
        ("https://thedocs.worldbank.org:8443" + XLSX_PATH, "is not thedocs.worldbank.org"),
        ("https://user@thedocs.worldbank.org" + XLSX_PATH, "is not thedocs.worldbank.org"),
        (XLSX_URL.replace("Monthly.xlsx", "Annual.xlsx"), "does not end in /CMO-Historical-Data-Monthly.xlsx"),
        (XLSX_URL + "?v=2", "has a query or fragment"),
    ],
)
def test_manual_url_checked(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, url: str, match: str) -> None:
    manual = _manual(tmp_path, env, url=url)
    env.offline = True
    assert bt.run(upload=False, manual=manual) == 1
    assert match in caplog.text
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize(
    ("at", "match"),
    [
        ("2026-11-29T10:15:00", "has no UTC offset"),
        ("yesterday", "is not ISO 8601"),
        ("2026-12-01T00:00:00Z", "is in the future"),
    ],
)
def test_manual_downloaded_at_checked(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, at: str, match: str) -> None:
    manual = _manual(tmp_path, env, at=at)
    assert bt.run(upload=False, manual=manual) == 1
    assert match in caplog.text
    assert not (tmp_path / "data").exists()


def test_manual_download_before_update_date_fails(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    manual = _manual(tmp_path, env, at="2026-11-01T12:00:00+05:00")  # workbook says updated 2026-11-03
    assert bt.run(upload=False, manual=manual) == 1
    assert "A4 date 2026-11-03 is after the retrieval date 2026-11-01 + 1 day" in caplog.text


def test_manual_args_go_together(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        bt.main(["--no-upload", "--xlsx-file", str(tmp_path / "x.xlsx")])
    assert exc.value.code == 2


def test_main_manual(tmp_path: Path, env: FakeWeb) -> None:
    manual = _manual(tmp_path, env)
    env.offline = True
    args = ["--no-upload", "--xlsx-file", str(manual.path), "--source-url", XLSX_URL, "--downloaded-at", "2026-11-29T05:15:00Z"]
    assert bt.main(args) == 0
    assert manifest(tmp_path)["extra"]["acquisition_method"] == "manual_download"


# --------------------------------------------------------------------------
# TLS: verification stays on
# --------------------------------------------------------------------------


def test_tls_failure_stops_with_fallback_message(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.tls_fail_host = "thedocs.worldbank.org"
    assert bt.run(upload=False) == 1
    msg = caplog.text
    assert "Pink Sheet workbook: TLS certificate verification failed for thedocs.worldbank.org" in msg
    assert "Verification stays on" in msg
    assert "--xlsx-file PATH --source-url URL --downloaded-at ISO8601" in msg
    assert not (tmp_path / "data").exists()


def test_tls_failure_on_page_names_host(env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.tls_fail_host = PAGE_HOST
    run_fails(caplog, "commodity markets page: TLS certificate verification failed for www.worldbank.org")
    assert "thedocs.worldbank.org" in caplog.text and "Verification stays on" in caplog.text


def test_other_http_errors_are_not_reported_as_tls(env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.page = page_html(("https://thedocs.worldbank.org/elsewhere/CMO-Historical-Data-Monthly.xlsx", "Monthly prices"))
    run_fails(caplog, "Pink Sheet workbook failed: HTTP 404")
    assert "TLS" not in caplog.text


def test_no_tls_bypass_in_jobs() -> None:
    jobs = Path(__file__).resolve().parents[2] / "jobs"
    pattern = re.compile(r"CERT_NONE|_create_unverified_context|check_hostname\s*=\s*False|verify\s*=\s*False")
    hits = [f"{p.name}:{i}" for p in sorted(jobs.rglob("*.py")) for i, line in enumerate(p.read_text("utf-8").splitlines(), 1) if pattern.search(line)]
    assert hits == []


# --------------------------------------------------------------------------
# Link discovery
# --------------------------------------------------------------------------


def test_link_relative_and_duplicates() -> None:
    html = page_html((XLSX_URL, "Monthly prices"), (XLSX_URL, " Monthly\n prices ")).decode()
    url, ev, w = bt.discover_link(html, bt.PAGE_URL)
    assert url == XLSX_URL and ev["links_to_same_url"] == 2 and w == []
    rel = page_html(("//thedocs.worldbank.org" + XLSX_PATH, "Monthly prices")).decode()
    assert bt.discover_link(rel, bt.PAGE_URL)[0] == XLSX_URL


@pytest.mark.parametrize(
    ("links", "match"),
    [
        ((), "found 0"),
        (((XLSX_URL, "Monthly prices"), (XLSX_URL.replace("abc123", "def456"), "Monthly prices")), "found 2"),
        ((("https://example.org" + XLSX_PATH, "Monthly prices"),), "is not thedocs.worldbank.org"),
        (((XLSX_URL.replace("https:", "http:"), "Monthly prices"),), "is not https"),
        ((("/en/doc/x/CMO-Historical-Data-Monthly.xlsx", "Monthly prices"),), "is not thedocs.worldbank.org"),
    ],
)
def test_link_failures(links: tuple[tuple[str, str], ...], match: str) -> None:
    with pytest.raises(bt.BrentError, match=re.escape(match)):
        bt.discover_link(page_html(*links).decode(), bt.PAGE_URL)


def test_link_failure_writes_nothing(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.page = page_html()
    run_fails(caplog, "expected exactly one link")
    assert env.requests == [f"https://{PAGE_HOST}{PAGE_PATH}"]
    assert not (tmp_path / "data").exists()


def test_link_text_and_content_type_warn(tmp_path: Path, env: FakeWeb) -> None:
    env.page = page_html((XLSX_URL, "Monthly data"))
    env.content_type = "application/octet-stream"
    assert bt.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "workbook link text is ['Monthly data'], expected ['Monthly prices']" in w
    assert "workbook Content-Type is 'application/octet-stream'" in w


# --------------------------------------------------------------------------
# xlsx reader and zip safety (raw kept, nothing processed)
# --------------------------------------------------------------------------


def _fails_after_raw(tmp_path: Path, caplog: pytest.LogCaptureFixture, match: str) -> None:
    run_fails(caplog, match)
    assert len(list((root(tmp_path) / "raw").rglob("*.xlsx"))) == 1
    assert not (root(tmp_path) / bt.PROCESSED_REL).exists()


def test_not_a_zip(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.xlsx = b"<html>maintenance</html>"
    _fails_after_raw(tmp_path, caplog, "not an xlsx (zip) file")


@pytest.mark.parametrize("target", ["../worksheets/sheet1.xml", "/xl/worksheets/sheet1.xml", "worksheets\\sheet1.xml"])
def test_unsafe_targets(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, target: str) -> None:
    env.book.targets["Monthly Prices"] = target
    _fails_after_raw(tmp_path, caplog, f"unsafe part target {target!r}")


@pytest.mark.parametrize("part", ["xl/workbook.xml", "xl/sharedStrings.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet3.xml"])
def test_dtd_refused(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, part: str) -> None:
    env.book.dtd_in = part
    _fails_after_raw(tmp_path, caplog, "XML with a DTD or entity declaration is refused")


def test_part_size_cap(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bt, "MAX_PART_BYTES", 20_000)
    _fails_after_raw(tmp_path, caplog, "xl/worksheets/sheet1.xml is ")


def test_file_size_cap(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bt, "MAX_XLSX_BYTES", 1000)
    run_fails(caplog, "Pink Sheet workbook: ")
    assert "(limit 1000)" in caplog.text
    assert not (tmp_path / "data").exists()


def test_missing_shared_strings_with_shared_cells(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    data = env.book.bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w") as dst:
        for info in src.infolist():
            if info.filename != "xl/sharedStrings.xml":
                dst.writestr(info, src.read(info))
    env.xlsx = buf.getvalue()
    _fails_after_raw(tmp_path, caplog, "part xl/sharedStrings.xml is missing")


def test_inline_strings_without_shared_part(tmp_path: Path, env: FakeWeb) -> None:
    env.book.shared_part = False
    assert bt.run(upload=False) == 0
    assert len(processed(tmp_path)) == 802


def test_missing_sheet(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.book.sheet_order = ["Monthly Indices", "Description"]
    _fails_after_raw(tmp_path, caplog, "sheet 'Monthly Prices' missing")


def test_cell_types(tmp_path: Path, env: FakeWeb) -> None:
    env.book.prices["C5"] = Rich("Crude oil, ", "Brent")  # rich text shared string
    env.book.prices["C6"] = Inline("($/bbl)")
    env.book.prices["C10"] = Formula(51.5)
    env.book.prices["C11"] = StrFormula("..")
    assert bt.run(upload=False) == 0
    rows = processed(tmp_path)
    assert rows["1960M04"]["value"] == 51.5
    assert "1960M05" not in rows
    w = warnings_text(tmp_path)
    assert "formula cell(s) in column C (cached value used): 2: C10, C11" in w
    assert "month(s) marked not available (left out of processed): 1: 1960M05" in w


# --------------------------------------------------------------------------
# Header, A4 and Description checks
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cells", "match"),
    [
        ({"C5": "Crude oil, Dubai"}, "Monthly Prices!C5 is 'Crude oil, Dubai', expected 'Crude oil, Brent'"),
        ({"C5": "Crude oil, average", "D5": "Crude oil, Brent"}, "'Crude oil, Brent' is in column D (not followed)"),
        ({"C6": "($/mt)"}, "Monthly Prices!C6 is '($/mt)'"),
        ({"A4": "Updated November 3rd"}, "expected 'Updated on <Month> <D>, <YYYY>'"),
        ({"A4": "Updated on Novembre 03, 2026"}, "unrecognised date"),
        ({"A4": "Updated on December 02, 2026"}, "A4 date 2026-12-02 is after the retrieval date 2026-11-30 + 1 day"),
    ],
)
def test_header_failures(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, cells: dict[str, str], match: str) -> None:
    env.book.prices.update(cells)
    _fails_after_raw(tmp_path, caplog, match)


def test_header_and_date_warnings(tmp_path: Path, env: FakeWeb) -> None:
    env.book.prices["A1"] = "World Bank Commodity Price Data"
    env.book.indices["A4"] = "Updated on November 04, 2026"
    env.book.description["A135"] = "Updated as of: November 2, 2026"
    env.book.description["T8"] = "Bloomberg Finance L.P.; World Bank."
    assert bt.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "Monthly Prices!A1 changed: 'World Bank Commodity Price Data'" in w
    assert "Monthly Indices!A4 date 2026-11-04 differs from Monthly Prices!A4 2026-11-03" in w
    assert "Description!A135 date 2026-11-02 differs from Monthly Prices!A4 2026-11-03" in w
    assert "Description!T8 changed: 'Bloomberg Finance L.P.; World Bank.'" in w and "re-check the attribution" in w
    assert manifest(tmp_path)["extra"]["source_credit_verbatim"] == "Bloomberg Finance L.P.; World Bank."


def test_description_row_found_by_text(tmp_path: Path, env: FakeWeb) -> None:
    d = env.book.description
    d["B9"], d["T9"] = d.pop("B8"), d.pop("T8")
    assert bt.run(upload=False) == 0
    assert manifest(tmp_path)["extra"]["cells_read"]["source_credit"] == "Description!T9"
    assert manifest(tmp_path)["warnings"] == []


@pytest.mark.parametrize("change", ["missing", "two"])
def test_description_row_must_be_unique(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, change: str) -> None:
    if change == "missing":
        del env.book.description["B8"]
        match = "Description: 0 rows whose B starts 'Crude oil, UK Brent'"
    else:
        env.book.description["B20"] = "Crude oil, UK Brent (old basis)"
        match = "Description: 2 rows whose B starts 'Crude oil, UK Brent' (rows [8, 20])"
    _fails_after_raw(tmp_path, caplog, match)


def test_stale_and_late_release_warn(tmp_path: Path, env: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    env.book.prices["A4"] = env.book.indices["A4"] = "Updated on November 12, 2026"
    env.book.description["A135"] = "Updated as of: November 12, 2026"
    monkeypatch.setattr(bt, "_today", lambda: date(2027, 1, 5))
    assert bt.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "A4 date 2026-11-12 is 54 days before retrieval (2027-01-05)" in w
    assert "A4 date 2026-11-12 is after the published_at rule date 2026-11-10 for 2026M10" in w


# --------------------------------------------------------------------------
# Months and values
# --------------------------------------------------------------------------


def _set_cell(env: FakeWeb, period: str, col: str, value: Any) -> None:
    env.book.prices[f"{col}{env.book.row_of(period)}"] = value


@pytest.mark.parametrize(
    ("period", "col", "value", "match"),
    [
        ("1990M05", "A", "1990M13", "Monthly Prices!A371: period '1990M13' is not YYYYMmm"),
        ("1990M05", "A", "1990-05", "period '1990-05' is not YYYYMmm"),
        ("1990M05", "A", "1990M04", "duplicate month(s) ['1990M04']"),
        ("1990M05", "C", None, "Monthly Prices!C371 (1990M05): blank value"),
        ("1990M05", "C", "n/a", "text value 'n/a'"),
        ("1990M05", "C", Err("#N/A"), "error cell '#N/A'"),
        ("1990M05", "C", 0.0, "value '0.0' is not a positive number"),
        ("1990M05", "C", -3.5, "is not a positive number"),
    ],
)
def test_value_failures(
    tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture, period: str, col: str, value: Any, match: str
) -> None:
    _set_cell(env, period, col, value)
    _fails_after_raw(tmp_path, caplog, match)
    assert len(list((root(tmp_path) / "interim").rglob("*.parquet"))) == 1  # interim kept


def test_gap_fails(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    months = [p for p in periods() if p not in ("1999M03", "1999M04")]
    env.book.set_months(months)
    _fails_after_raw(tmp_path, caplog, "missing month(s) inside the span: 1999M03, 1999M04")


def test_latest_month_at_update_month_fails(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.book.set_months(periods(last="2026M11"))
    _fails_after_raw(tmp_path, caplog, "latest month 2026M11 is not before the A4 month 2026M11")


def test_truncated_fails(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    env.book.set_months(periods(first="2000M01"))
    _fails_after_raw(tmp_path, caplog, "Monthly Prices: 322 data rows, expected at least 600 (truncated?)")


def test_value_and_month_warnings(tmp_path: Path, env: FakeWeb) -> None:
    months = periods(first="1960M02", last="2026M09")
    values: list[Any] = [value_for(i) for i in range(len(months))]
    idx = {p: i for i, p in enumerate(months)}
    values[idx["1974M01"]] = values[idx["1973M12"]] * 3.2  # reviewed: no warning
    values[idx["1974M02"]] = values[idx["1974M01"]]
    values[idx["1986M02"]] = 0.9  # below 1, and a large move
    values[idx["2010M06"]] = 250.0
    values[idx["2012M01"]] = ".."
    values[idx["2012M02"]] = "…"
    env.book.set_months(months, values)
    assert bt.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "first month is 1960M02, expected 1960M01" in w
    assert "latest month 2026M09 is earlier than the month before the A4 date 2026-11-03" in w
    assert "month(s) marked not available (left out of processed): 2: 2012M01, 2012M02" in w
    assert "value(s) outside 1 to 200: 2: 1986M02 (0.9), 2010M06 (250)" in w
    # 1974M03 drops back from the synthetic spike: only 1974M01 itself is reviewed.
    assert "month-on-month log move(s) above 0.5, not reviewed: 5: 1974M03 (" in w
    assert "1986M02 (57.1 -> 0.9, log -4.15)" in w
    assert "1974M01" not in w
    rows = processed(tmp_path)
    assert "2012M01" not in rows and "2012M02" not in rows and rows["2012M03"]["value"] == value_for(idx["2012M03"])


# --------------------------------------------------------------------------
# Second run: first seen, published_at, revisions
# --------------------------------------------------------------------------


def _second_release(env: FakeWeb, updated: date, last: str, values: dict[str, Any] | None = None, first: str = "1960M01") -> None:
    text = f"Updated on {updated.strftime('%B %d, %Y')}"
    env.book.prices["A4"] = env.book.indices["A4"] = text
    env.book.description["A135"] = f"Updated as of: {updated.strftime('%B')} {updated.day}, {updated.year}"
    months = periods(first=first, last=last)
    base = bt.month_index(bt.month_start("1960M01"))
    vals = [value_for(bt.month_index(bt.month_start(p)) - base) for p in months]
    for p, v in (values or {}).items():
        vals[months.index(p)] = v
    env.book.set_months(months, vals)


def test_second_run_first_seen_and_published_at(tmp_path: Path, env: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    assert bt.run(upload=False) == 0
    first = processed(tmp_path)
    clear_run_files(tmp_path)

    # December release, late (the 12th): 2026M11 is new.
    _second_release(env, date(2026, 12, 12), "2026M11")
    monkeypatch.setattr(bt, "_today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(bt, "_now", lambda: datetime(2026, 12, 14, 6, 0, tzinfo=UTC))
    assert bt.run(upload=False) == 0
    rows = processed(tmp_path)
    old = rows["2026M10"]
    assert old["first_seen_run_id"] == first["2026M10"]["first_seen_run_id"] == "20261130T060000Z"
    assert old["first_seen_after_initial_run"] is False and old["published_at_basis"] == "pinksheet_m_plus_1_day10"
    assert old["source_updated_on"] == date(2026, 12, 12) and old["first_seen_source_updated_on"] == date(2026, 11, 3)
    new = rows["2026M11"]
    assert new["first_seen_after_initial_run"] is True and new["first_seen_run_id"] == "20261214T060000Z"
    assert new["published_at_rule"] == eod_pkt_utc(date(2026, 12, 10))
    assert new["published_at"] == eod_pkt_utc(date(2026, 12, 13))  # A4 + 1 day wins
    assert new["published_at_basis"] == "pinksheet_updated_on_plus_1d"
    w = manifest(tmp_path)["warnings"]
    assert any("after the published_at rule date 2026-12-10 for 2026M11" in x for x in w)
    assert not any("since previous run" in x for x in w)  # a new month is not a warning
    assert run_log(tmp_path)["revision_details"]["added"] == [{"period": "2026M11", "current": new["value"]}]
    clear_run_files(tmp_path)

    # January release on time: 2026M12 is new, the rule wins; carry-over holds.
    _second_release(env, date(2027, 1, 5), "2026M12")
    monkeypatch.setattr(bt, "_today", lambda: date(2027, 1, 6))
    monkeypatch.setattr(bt, "_now", lambda: datetime(2027, 1, 6, 6, 0, tzinfo=UTC))
    assert bt.run(upload=False) == 0
    rows = processed(tmp_path)
    assert rows["2026M12"]["published_at"] == eod_pkt_utc(date(2027, 1, 10))
    assert rows["2026M12"]["published_at_basis"] == "pinksheet_m_plus_1_day10"
    assert rows["2026M11"]["published_at"] == eod_pkt_utc(date(2026, 12, 13))  # unchanged
    assert rows["2026M11"]["first_seen_source_updated_on"] == date(2026, 12, 12)
    assert manifest(tmp_path)["extra"]["published_at_basis_counts"] == {"pinksheet_m_plus_1_day10": 803, "pinksheet_updated_on_plus_1d": 1}


def test_revisions(tmp_path: Path, env: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    assert bt.run(upload=False) == 0
    clear_run_files(tmp_path)
    base = processed(tmp_path)
    _second_release(
        env,
        date(2026, 12, 2),
        "2026M11",
        values={
            "2026M08": base["2026M08"]["value"] + 0.3,
            "2026M07": base["2026M07"]["value"] - 0.1,
            "2026M06": base["2026M06"]["value"] + 1e-9,  # float noise: not a revision
            "2026M05": "..",
        },
        first="1959M12",  # one month added before the old start
    )
    monkeypatch.setattr(bt, "_now", lambda: datetime(2026, 12, 3, 6, 0, tzinfo=UTC))
    monkeypatch.setattr(bt, "_today", lambda: date(2026, 12, 3))
    assert bt.run(upload=False) == 0
    w = manifest(tmp_path)["warnings"]
    big = f"{base['2026M08']['value']:.6g} -> {base['2026M08']['value'] + 0.3:.6g}"
    assert f"Brent since previous run: 2 revised (largest 2026M08: {big}, +0.3); 1 became not available; 1 back-filled (full list in run log)" in w
    rev = manifest(tmp_path)["extra"]["last_run"]["revisions"]
    assert rev["changed"] == 2 and rev["became_not_available"] == 1 and rev["backfilled"] == 1 and rev["added"] == 1
    assert rev["removed"] == 0 and rev["same_url"] is True and rev["same_sha256"] is False
    assert rev["previous_source_updated_on"] == "2026-11-03"
    details = run_log(tmp_path)["revision_details"]
    assert [c["period"] for c in details["changed"]] == ["2026M07", "2026M08"]
    assert details["backfilled"][0]["period"] == "1959M12"
    assert not any("A4 date did not change" in x for x in w)


def test_values_moved_without_a4_change(tmp_path: Path, env: FakeWeb) -> None:
    assert bt.run(upload=False) == 0
    clear_run_files(tmp_path)
    _set_cell(env, "2000M01", "C", 33.3)
    assert bt.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "values moved since previous run (1 change(s)) but the A4 date did not change (2026-11-03)" in w
    assert "workbook differs from the previous run's (SHA-256) but the A4 date did not change (2026-11-03)" in w


def test_a4_going_back_warns(tmp_path: Path, env: FakeWeb) -> None:
    assert bt.run(upload=False) == 0
    clear_run_files(tmp_path)
    _second_release(env, date(2026, 11, 2), "2026M10")
    assert bt.run(upload=False) == 0
    assert "A4 date went back from 2026-11-03 to 2026-11-02" in warnings_text(tmp_path)


def test_identical_second_run_has_no_warnings(tmp_path: Path, env: FakeWeb, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    assert bt.run(upload=False) == 0
    clear_run_files(tmp_path)
    assert bt.run(upload=False) == 0
    assert manifest(tmp_path)["warnings"] == []
    assert manifest(tmp_path)["extra"]["last_run"]["revisions"]["same_sha256"] is True
    assert "workbook is identical to the previous run's" in caplog.text


def test_previous_load_failure_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def broken(*a: Any, **k: Any) -> Path:
        raise OSError("network down")

    monkeypatch.setattr(bt, "hf_download", broken)
    assert bt.run(upload=True) == 1
    assert "could not load the previous processed file (OSError: network down)" in caplog.text
    assert not (root(tmp_path) / bt.PROCESSED_REL).exists()


def test_previous_without_first_seen_columns_stops(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    (root(tmp_path) / "processed").mkdir(parents=True)
    pq.write_table(pa.table({"period": ["2020M01"], "value": [1.0]}), root(tmp_path) / bt.PROCESSED_REL)
    run_fails(caplog, "previous processed file lacks columns")


# --------------------------------------------------------------------------
# Rule dates and constants
# --------------------------------------------------------------------------


def test_rule_dates() -> None:
    assert bt.rule_date(date(2026, 10, 1)) == eod_pkt_utc(date(2026, 11, 10))
    assert bt.rule_date(date(2026, 12, 1)) == eod_pkt_utc(date(2027, 1, 10))
    assert bt.rule_date(date(2026, 10, 1)) == datetime(2026, 11, 10, 18, 59, 59, tzinfo=UTC)


def test_reviewed_constants() -> None:
    assert bt.SOURCE_CREDIT == (
        "Bloomberg Finance L.P.; Energy Intelligence Group (EIG); Organization of Petroleum Exporting Countries (OPEC); World Bank"
    )
    assert bt.REVIEWED_SOURCE_CREDIT.startswith("Bloomberg Finance L.P. Finance L.P.;")
    assert bt.REVIEWED_MOVES == {"1974M01", "2020M03"}
    assert (bt.LOW, bt.HIGH, bt.MAX_LOG_MOVE, bt.RULE_DAY) == (1.0, 200.0, 0.5, 10)
