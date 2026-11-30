"""Tests for backend/jobs/macro_worldbank_wdi.py.

Offline only: every HTTP request goes to a fake ``_fetch_once``. Responses are
synthetic, shaped like the manual downloads of 2026-11-28:

* ``/v2/sources/2``: ``[{"page": "1", ...}, [{"id": "2", "lastupdated":
  "2026-11-11", "name": "World Development Indicators", "code": "WDI", ...}]]``;
* ``/v2/indicator/<code>``: ``[{...}, [{"id", "name", "unit": "", "source":
  {"id": "2", ...}, "sourceNote", "sourceOrganization", "topics"}]]``;
* ``/v2/country/PAK/indicator/<code>``: ``[{"page": 1, "pages": 1,
  "per_page": 1000, "total": 66, "sourceid": "2", "lastupdated": ...},
  [{"indicator": {"id", "value"}, "country": {"id": "PK", "value":
  "Pakistan"}, "countryiso3code": "PAK", "date": "2025", "value": 3.69,
  "unit": "", "obs_status": "", "decimal": 1}, ...]]``, newest year first,
  1960-2025, null values before a series' first year.
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from jobs import common
from jobs import macro_worldbank_wdi as wb

TODAY = date(2026, 11, 28)
UPDATED = "2026-11-11"
LAST_YEAR = 2025
HOST = "api.worldbank.org"
SOURCE_PATH = "/v2/sources/2"
CODES = [s.code for s in wb.SERIES]


def ind_path(code: str) -> str:
    return f"/v2/indicator/{code}"


def data_path(code: str) -> str:
    return f"/v2/country/PAK/indicator/{code}"


def value_for(year: int) -> float:
    return round(1.0 + (year % 7) / 10, 2)  # 1.0 to 1.6: inside every series' range


def row(code: str, year: int, value: Any, **override: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "indicator": {"id": code, "value": wb.BY_CODE[code].name if code in wb.BY_CODE else code},
        "country": {"id": "PK", "value": "Pakistan"},
        "countryiso3code": "PAK",
        "date": str(year),
        "value": value,
        "unit": "",
        "obs_status": "",
        "decimal": 1,
    }
    rec.update(override)
    return rec


def default_rows(code: str) -> list[dict[str, Any]]:
    s = wb.BY_CODE[code]
    out = []
    for year in range(LAST_YEAR, 1959, -1):
        has = year >= s.first_year and year not in s.known_gaps
        out.append(row(code, year, value_for(year) if has else None))
    return out


def data_body(rows: list[dict[str, Any]], updated: str = UPDATED, **header: Any) -> bytes:
    h = {"page": 1, "pages": 1, "per_page": 1000, "total": len(rows), "sourceid": "2", "lastupdated": updated}
    h.update(header)
    return json.dumps([h, rows]).encode()


def source_body(updated: str = UPDATED, **override: Any) -> bytes:
    src = {"id": "2", "lastupdated": updated, "name": "World Development Indicators", "code": "WDI",
           "description": "", "url": "", "dataavailability": "Y", "metadataavailability": "Y", "concepts": "3"}
    src.update(override)
    return json.dumps([{"page": "1", "pages": "1", "per_page": "50", "total": "1"}, [src]]).encode()


def indicator_body(code: str, **override: Any) -> bytes:
    ind = {"id": code, "name": wb.BY_CODE[code].name, "unit": "", "source": {"id": "2", "value": "World Development Indicators"},
           "sourceNote": "note", "sourceOrganization": "org", "topics": [{"id": "3", "value": "Economy & Growth"}]}
    ind.update(override)
    return json.dumps([{"page": 1, "pages": 1, "per_page": "50", "total": 1}, [ind]]).encode()


class FakeApi:
    def __init__(self) -> None:
        self.updated = UPDATED
        self.rows = {c: default_rows(c) for c in CODES}
        self.routes: dict[str, Any] = {}
        self.requests: list[str] = []
        self.refresh()

    def refresh(self) -> None:
        self.routes[SOURCE_PATH] = source_body(self.updated)
        for c in CODES:
            self.routes[ind_path(c)] = indicator_body(c)
            self.routes[data_path(c)] = data_body(self.rows[c], self.updated)

    def set(self, code: str, year: int, value: Any, **override: Any) -> None:
        rows = [r for r in self.rows[code] if r["date"] != str(year)]
        rows.append(row(code, year, value, **override))
        self.rows[code] = sorted(rows, key=lambda r: r["date"], reverse=True)
        self.refresh()

    def __call__(self, url: str, headers: Any, timeout: float, body: bytes | None = None) -> common.HttpResponse:
        parts = urllib.parse.urlsplit(url)
        assert parts.netloc == HOST, url
        if parts.path == "/robots.txt":
            return common.HttpResponse(url, 404, {}, b"")
        self.requests.append(url)
        route = self.routes.get(parts.path)
        if route is None:
            return common.HttpResponse(url, 404, {}, b"not found")
        if isinstance(route, int):
            return common.HttpResponse(url, route, {}, b"error")
        return common.HttpResponse(url, 200, {"content-type": "application/json"}, route)

    def paths(self) -> list[str]:
        return [urllib.parse.urlsplit(u).path for u in self.requests]

    def params(self, i: int) -> dict[str, str]:
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.requests[i]).query))


@pytest.fixture(autouse=True)
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    api = FakeApi()
    monkeypatch.setattr(common, "_fetch_once", api)  # no real network, ever
    monkeypatch.setattr(common, "_robots_cache", {})
    monkeypatch.setattr(common, "_wait_for_host", lambda host, interval: None)
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    monkeypatch.setattr(common, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(common, "ENV_FILE", tmp_path / "no.env")
    monkeypatch.setattr(wb, "LOCAL_ROOT", tmp_path / "data" / "macro" / "worldbank_wdi")
    monkeypatch.setattr(wb, "_today", lambda: TODAY)
    clean_git = lambda: {"commit": "0" * 40, "dirty": False}
    monkeypatch.setattr(common, "git_info", clean_git)
    monkeypatch.setattr(wb, "git_info", clean_git)

    def no_upload(*a: Any, **k: Any) -> str:
        raise AssertionError("upload_to_hf must not be called")

    monkeypatch.setattr(wb, "upload_to_hf", no_upload)
    monkeypatch.setattr(wb, "hf_download", lambda *a, **k: None)
    return api


def root(tmp_path: Path) -> Path:
    return tmp_path / "data" / "macro" / "worldbank_wdi"


def manifest(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "manifests" / "macro_worldbank_wdi.json").read_text("utf-8"))


def processed(tmp_path: Path) -> dict[tuple[str, int], dict[str, Any]]:
    rows = pq.read_table(root(tmp_path) / wb.PROCESSED_REL).to_pylist()
    return {(r["series_key"], r["observation_year"]): r for r in rows}


def run_log(tmp_path: Path) -> dict[str, Any]:
    return json.loads(next((root(tmp_path) / "runs").rglob("run-*.json")).read_text("utf-8"))


def warnings_text(tmp_path: Path) -> str:
    return "\n".join(manifest(tmp_path)["warnings"])


def clear_run_files(tmp_path: Path) -> None:
    for sub in ("raw", "interim", "runs"):
        shutil.rmtree(root(tmp_path) / sub)


def eod_pkt_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 18, 59, 59, tzinfo=UTC)  # 23:59:59 PKT


def expected_rows() -> int:
    return sum(LAST_YEAR - s.first_year + 1 - len(s.known_gaps) for s in wb.SERIES)


# --------------------------------------------------------------------------
# Happy path
# --------------------------------------------------------------------------


def test_run_no_upload(tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    assert wb.run(upload=False) == 0

    assert env.paths() == [SOURCE_PATH] + [ind_path(c) for c in CODES] + [data_path(c) for c in CODES]
    assert env.params(0) == {"format": "json"}
    assert env.params(1) == {"format": "json"}
    assert env.params(12) == {"source": "2", "format": "json", "per_page": "1000"}

    raw = sorted(p.name for p in (root(tmp_path) / "raw").rglob("*.json"))
    assert len(raw) == 1 + 2 * len(CODES)
    assert next((root(tmp_path) / "raw").rglob("*_wdi_source_2.json")).read_bytes() == env.routes[SOURCE_PATH]
    gdp_raw = next((root(tmp_path) / "raw").rglob("*_NY.GDP.MKTP.KD.ZG_data.json"))
    assert gdp_raw.read_bytes() == env.routes[data_path("NY.GDP.MKTP.KD.ZG")]

    rows = processed(tmp_path)
    assert len(rows) == expected_rows()
    assert ("NY.GDP.MKTP.KD.ZG", 1960) not in rows  # null value: interim only
    g = rows[("NY.GDP.MKTP.KD.ZG", 2024)]
    assert g["series_name"] == "GDP growth (annual %)" and g["country_iso3"] == "PAK"
    assert g["value"] == value_for(2024) and g["unit"] is None and g["observation_status"] is None
    assert g["decimal"] == 1 and g["is_fiscal_year"] is True
    assert g["source_last_updated"] == date(2026, 11, 11)
    assert g["published_at"] == eod_pkt_utc(date(2025, 12, 31))
    assert g["published_at_rule"] == g["published_at"]
    assert g["published_at_basis"] == "wdi_dec31_next_year"
    assert g["first_seen_after_initial_run"] is False and g["first_seen_run_id"] == g["run_id"]
    assert g["source_endpoint"] == "https://api.worldbank.org/v2/country/PAK/indicator/NY.GDP.MKTP.KD.ZG"
    for code, year in (("DT.DOD.DECT.GN.ZS", 2024), ("DT.TDS.DECT.EX.ZS", 2024), ("SL.UEM.TOTL.NE.ZS", 2021)):
        d = rows[(code, year)]
        assert d["published_at"] == eod_pkt_utc(date(year + 2, 6, 30))
        assert d["published_at_basis"] == "wdi_jun30_year_plus_2"
    assert rows[("FP.CPI.TOTL.ZG", 2024)]["is_fiscal_year"] is None
    assert rows[("NE.IMP.GNFS.ZS", 2024)]["is_fiscal_year"] is True
    assert ("SL.UEM.TOTL.NE.ZS", 2023) not in rows  # known gap, no warning

    interim = pq.read_table(next((root(tmp_path) / "interim").rglob("*.parquet"))).to_pylist()
    assert len(interim) == 66 * len(CODES)
    assert interim[0]["value"] == str(value_for(LAST_YEAR)) and interim[0]["decimal"] == "1"  # JSON text kept

    m = manifest(tmp_path)
    assert m["id"] == "macro_worldbank_wdi" and m["script"] == "backend/jobs/macro_worldbank_wdi.py"
    assert m["fetch_mode"] == "append_only_snapshot"
    assert m["hf_path"] is None and m["row_count"] == len(rows)
    assert m["date_range"] == {"min": "1960-01-01", "max": "2025-12-31"}
    assert m["warnings"] == []
    assert m["extra"]["citation"] == (
        "World Bank, World Development Indicators (WDI), Pakistan, 11 annual series, 1960 to 2025; "
        f"WDI last updated 2026-11-11; retrieved {datetime.now(UTC).strftime('%d-%b-%Y')} from the "
        "World Bank Indicators API (api.worldbank.org/v2). External debt series (DT.DOD.DECT.GN.ZS, "
        "DT.TDS.DECT.EX.ZS) are produced by World Bank International Debt Statistics. Licence: CC BY 4.0."
    )
    assert m["extra"]["licence"].startswith("Creative Commons Attribution 4.0")
    assert m["extra"]["coverage"]["SL.UEM.TOTL.NE.ZS"]["missing_years_inside_span"] == [2017, 2022, 2023, 2024]
    assert m["extra"]["last_run"]["revisions"] == {"previous": None}
    assert caplog.records[-1].getMessage().endswith("; 0 warning(s); exit code 0")


def test_upload_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, list[str]]] = []

    def fake_upload(local: Any, path_in_repo: str, stream: str, **kw: Any) -> str:
        common.check_hf_path(path_in_repo, stream)
        local = Path(local)
        names = sorted(p.relative_to(local).as_posix() for p in local.rglob("*") if p.is_file()) if local.is_dir() else [local.name]
        calls.append((path_in_repo, names))
        return "rev1"

    monkeypatch.setattr(wb, "upload_to_hf", fake_upload)
    assert wb.run(upload=True) == 0
    assert [c[0] for c in calls] == ["macro/worldbank_wdi/", "macro/worldbank_wdi/manifest.json"]
    # 23 raw, interim, processed, run log
    assert "processed/worldbank_wdi.parquet" in calls[0][1] and len(calls[0][1]) == 26
    assert manifest(tmp_path)["hf_revision"] == "rev1"


def test_series_constants() -> None:
    assert CODES == [
        "NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "BN.CAB.XOKA.GD.ZS", "FI.RES.TOTL.MO", "NE.EXP.GNFS.ZS",
        "NE.IMP.GNFS.ZS", "BX.TRF.PWKR.DT.GD.ZS", "BX.KLT.DINV.WD.GD.ZS", "SL.UEM.TOTL.NE.ZS",
        "DT.DOD.DECT.GN.ZS", "DT.TDS.DECT.EX.ZS",
    ]
    assert "SL.UEM.TOTL.ZS" not in wb.BY_CODE  # modelled ILO series is not used
    late = {s.code for s in wb.SERIES if s.rule == wb.RULE_JUN30_Y2}
    assert late == {"DT.DOD.DECT.GN.ZS", "DT.TDS.DECT.EX.ZS", "SL.UEM.TOTL.NE.ZS"}
    assert {s.code for s in wb.SERIES if s.is_fiscal_year} == {"NY.GDP.MKTP.KD.ZG", "NE.EXP.GNFS.ZS", "NE.IMP.GNFS.ZS"}
    assert wb.BY_CODE["SL.UEM.TOTL.NE.ZS"].known_gaps == {2017, 2022, 2023, 2024}
    assert {s.code: s.first_year for s in wb.SERIES} == {
        "NY.GDP.MKTP.KD.ZG": 1961, "FP.CPI.TOTL.ZG": 1960, "BN.CAB.XOKA.GD.ZS": 1976, "FI.RES.TOTL.MO": 1976,
        "NE.EXP.GNFS.ZS": 1960, "NE.IMP.GNFS.ZS": 1960, "BX.TRF.PWKR.DT.GD.ZS": 1976,
        "BX.KLT.DINV.WD.GD.ZS": 1970, "SL.UEM.TOTL.NE.ZS": 1971, "DT.DOD.DECT.GN.ZS": 1970,
        "DT.TDS.DECT.EX.ZS": 1976,
    }


# --------------------------------------------------------------------------
# Probe and metadata: checked before anything is written
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "probe",
    [
        source_body(id="6"),
        source_body(name="International Debt Statistics"),
        source_body(lastupdated=""),
        source_body(lastupdated="11/11/2026"),
        json.dumps([{"page": "1"}, []]).encode(),
        json.dumps([{"message": [{"id": "120", "key": "Invalid value", "value": "The provided parameter value is not valid"}]}]).encode(),
        b"<html>maintenance</html>",
    ],
)
def test_probe_mismatch_aborts(tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture, probe: bytes) -> None:
    env.routes[SOURCE_PATH] = probe
    assert wb.run(upload=False) == 1
    assert env.paths() == [SOURCE_PATH]
    assert not (tmp_path / "data").exists()
    assert "probe" in caplog.text


@pytest.mark.parametrize(
    ("override", "match"),
    [
        ({"name": "GDP growth (annual)"}, "name mismatch"),
        ({"id": "NY.GDP.MKTP.CD"}, "id 'NY.GDP.MKTP.CD'"),
        ({"source": {"id": "6", "value": "International Debt Statistics"}}, "is not WDI"),
    ],
)
def test_indicator_mismatch_aborts_before_data(
    tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture, override: dict[str, Any], match: str
) -> None:
    env.routes[ind_path("NY.GDP.MKTP.KD.ZG")] = indicator_body("NY.GDP.MKTP.KD.ZG", **override)
    assert wb.run(upload=False) == 1
    assert match in caplog.text
    assert not any(p.startswith("/v2/country/") for p in env.paths())
    assert not (tmp_path / "data").exists()


def test_http_error_fails(tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture) -> None:
    env.routes[data_path("FI.RES.TOTL.MO")] = 400
    assert wb.run(upload=False) == 1
    assert "FI.RES.TOTL.MO data failed: HTTP 400" in caplog.text
    assert not (tmp_path / "data").exists()


# --------------------------------------------------------------------------
# Failures in the data (raw files kept, nothing processed)
# --------------------------------------------------------------------------


def _set_data(env: FakeApi, code: str, body: bytes) -> None:
    env.routes[data_path(code)] = body


@pytest.mark.parametrize(
    ("make", "match"),
    [
        (lambda: data_body(default_rows("FP.CPI.TOTL.ZG"), pages=2), "2 pages"),
        (lambda: data_body(default_rows("FP.CPI.TOTL.ZG"), total=70), "header total 70 != 66"),
        (lambda: data_body(default_rows("FP.CPI.TOTL.ZG"), sourceid="6"), "header sourceid '6'"),
        (lambda: json.dumps([{"page": 1, "pages": 1, "per_page": 1000, "total": 0, "sourceid": "2", "lastupdated": UPDATED}, None]).encode(), "no rows"),
        (lambda: data_body(default_rows("FP.CPI.TOTL.ZG")[:1] + [row("FP.CPI.TOTL.ZG", 2024, 1.0, countryiso3code="IND")]), "for country 'IND'"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2025, 1.0), row("NY.GDP.MKTP.KD.ZG", 2024, 1.0)]), "row for indicator 'NY.GDP.MKTP.KD.ZG'"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2025, 1.0), row("FP.CPI.TOTL.ZG", "2024Q1", 1.0)]), "'2024Q1' is not a four-digit year"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2027, 1.0), row("FP.CPI.TOTL.ZG", 2025, 1.0)]), "year 2027 is after 2026"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2025, 1.0), row("FP.CPI.TOTL.ZG", 2025, 1.1)]), "duplicate year 2025"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2025, "n/a"), row("FP.CPI.TOTL.ZG", 2024, 1.0)]), "non-numeric value 'n/a'"),
        (lambda: data_body([row("FP.CPI.TOTL.ZG", 2025, 1.0), row("FP.CPI.TOTL.ZG", 2024, None)]), "1 year(s) with a value"),
        (lambda: json.dumps([{"message": [{"id": "175", "key": "Invalid format"}]}]).encode(), "API error"),
    ],
)
def test_bad_data_fails(tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture, make: Any, match: str) -> None:
    _set_data(env, "FP.CPI.TOTL.ZG", make())
    assert wb.run(upload=False) == 1
    assert match in caplog.text
    assert len(list((root(tmp_path) / "raw").rglob("*.json"))) == 1 + 2 * len(CODES)  # raw kept
    assert not (root(tmp_path) / wb.PROCESSED_REL).exists()


# --------------------------------------------------------------------------
# Warnings
# --------------------------------------------------------------------------


def test_warnings(tmp_path: Path, env: FakeApi) -> None:
    env.set("NY.GDP.MKTP.KD.ZG", 1960, 2.0)  # first year 1960, expected 1961
    env.set("FP.CPI.TOTL.ZG", 1999, None)  # new gap
    env.set("BN.CAB.XOKA.GD.ZS", 2008, -15.5)  # outside -15 to 10
    env.set("FI.RES.TOTL.MO", 2020, 2.5, obs_status="E", unit="months", extraThing="x")
    env.set("NE.EXP.GNFS.ZS", 2020, 10.0, decimal="one")
    env.routes[data_path("NE.IMP.GNFS.ZS")] = data_body(env.rows["NE.IMP.GNFS.ZS"], "2026-11-05")
    assert wb.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "first year with data different from SERIES first_year: 1: NY.GDP.MKTP.KD.ZG (1960, expected 1961)" in w
    assert "missing years inside a series' span, not in known_gaps: 1: FP.CPI.TOTL.ZG [1999]" in w
    assert "value(s) outside the series' plausible range: 1: BN.CAB.XOKA.GD.ZS 2008 (-15.5, range -15 to 10)" in w
    assert "non-empty unit(s): 1: FI.RES.TOTL.MO 2020 ('months')" in w
    assert "non-empty obs_status: 1: FI.RES.TOTL.MO 2020 ('E')" in w
    assert "non-integer decimal(s): 1: NE.EXP.GNFS.ZS 2020 ('one')" in w
    assert "unknown field names in data rows (kept in interim extra_fields): ['extraThing']" in w
    assert "data page lastupdated different from the probe's (2026-11-11): 1: NE.IMP.GNFS.ZS (2026-11-05)" in w
    r = processed(tmp_path)[("FI.RES.TOTL.MO", 2020)]
    assert r["observation_status"] == "E" and r["unit"] == "months"
    assert processed(tmp_path)[("NE.EXP.GNFS.ZS", 2020)]["decimal"] is None


def test_stale_warns(tmp_path: Path, env: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wb, "_today", lambda: date(2028, 1, 5))
    assert wb.run(upload=False) == 0
    assert "latest year more than 2 years before 2028: 11: NY.GDP.MKTP.KD.ZG (latest 2025)" in warnings_text(tmp_path)


def test_integer_values_parse(tmp_path: Path, env: FakeApi) -> None:
    env.set("SL.UEM.TOTL.NE.ZS", 2021, 6)  # JSON integer, as in the real response
    assert wb.run(upload=False) == 0
    assert processed(tmp_path)[("SL.UEM.TOTL.NE.ZS", 2021)]["value"] == 6.0


# --------------------------------------------------------------------------
# Second run: first seen, published_at, revisions
# --------------------------------------------------------------------------


def test_second_run_first_seen_and_revisions(tmp_path: Path, env: FakeApi) -> None:
    assert wb.run(upload=False) == 0
    first = processed(tmp_path)
    clear_run_files(tmp_path)

    env.updated = "2026-12-16"
    env.set("NY.GDP.MKTP.KD.ZG", 2010, value_for(2010) + 0.5)
    env.set("NY.GDP.MKTP.KD.ZG", 2011, value_for(2011) - 0.1)
    env.set("FP.CPI.TOTL.ZG", LAST_YEAR, None)  # removed
    env.set("SL.UEM.TOTL.NE.ZS", 2023, 5.5)  # back-filled survey year
    env.set("NE.EXP.GNFS.ZS", 2026, 9.9)  # new year
    env.set("FI.RES.TOTL.MO", 2000, value_for(2000), obs_status="E")  # status only
    assert wb.run(upload=False) == 0

    rows = processed(tmp_path)
    w = manifest(tmp_path)["warnings"]
    assert "NY.GDP.MKTP.KD.ZG since previous run: 2 revised (largest 2010: 1.1 -> 1.6, +0.5) (full list in run log)" in w
    assert "FP.CPI.TOTL.ZG since previous run: 1 removed (full list in run log)" in w
    assert "SL.UEM.TOTL.NE.ZS since previous run: 1 back-filled (full list in run log)" in w
    assert "FI.RES.TOTL.MO since previous run: 1 status change(s) (full list in run log)" in w
    assert not any("NE.EXP.GNFS.ZS since previous run" in x for x in w)  # a new year is not a warning
    assert not any("lastupdated did not change" in x for x in w)

    details = run_log(tmp_path)["revision_details"]["by_series"]
    assert [c["year"] for c in details["NY.GDP.MKTP.KD.ZG"]["changed"]] == [2010, 2011]
    assert details["NE.EXP.GNFS.ZS"]["added"] == [{"year": 2026, "current": 9.9}]
    rev = manifest(tmp_path)["extra"]["last_run"]["revisions"]
    assert rev["changed"] == 2 and rev["removed"] == 1 and rev["backfilled"] == 1 and rev["added"] == 1
    assert rev["previous_source_last_updated"] == UPDATED

    # Rows from the first run keep their first-seen fields and rule dates.
    old = rows[("NY.GDP.MKTP.KD.ZG", 2010)]
    assert old["first_seen_run_id"] == first[("NY.GDP.MKTP.KD.ZG", 2010)]["first_seen_run_id"]
    assert old["first_seen_after_initial_run"] is False
    assert old["published_at_basis"] == "wdi_dec31_next_year"
    assert old["source_last_updated"] == date(2026, 12, 16)
    # Back-filled 2023: rule 30 Jun 2025 is before the fetch date, so the fetch date wins.
    back = rows[("SL.UEM.TOTL.NE.ZS", 2023)]
    fetched_pkt = back["fetched_at"].astimezone(wb.PKT).date()
    assert back["first_seen_after_initial_run"] is True
    assert back["published_at"] == eod_pkt_utc(fetched_pkt)
    assert back["published_at_rule"] == eod_pkt_utc(date(2025, 6, 30))
    assert back["published_at_basis"] == "wdi_first_seen_fetch_date"
    # New year 2026: the rule (31 Dec 2027) is later than the fetch date.
    new = rows[("NE.EXP.GNFS.ZS", 2026)]
    assert new["first_seen_after_initial_run"] is True
    assert new["published_at"] == eod_pkt_utc(date(2027, 12, 31))
    assert new["published_at_basis"] == "wdi_dec31_next_year"
    assert ("FP.CPI.TOTL.ZG", LAST_YEAR) not in rows


def test_values_moved_without_lastupdated_change(tmp_path: Path, env: FakeApi) -> None:
    assert wb.run(upload=False) == 0
    clear_run_files(tmp_path)
    env.set("FP.CPI.TOTL.ZG", 2015, 3.3)
    assert wb.run(upload=False) == 0
    w = warnings_text(tmp_path)
    assert "values moved since previous run (1 change(s)) but WDI lastupdated did not change (2026-11-11)" in w


def test_unchanged_second_run_has_no_warnings(tmp_path: Path, env: FakeApi) -> None:
    assert wb.run(upload=False) == 0
    clear_run_files(tmp_path)
    assert wb.run(upload=False) == 0
    assert manifest(tmp_path)["warnings"] == []
    assert manifest(tmp_path)["extra"]["last_run"]["revisions"]["changed"] == 0


def test_previous_load_failure_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def broken(*a: Any, **k: Any) -> Path:
        raise OSError("network down")

    monkeypatch.setattr(wb, "hf_download", broken)
    assert wb.run(upload=True) == 1
    assert "could not load the previous processed file (OSError: network down)" in caplog.text
    assert not (root(tmp_path) / wb.PROCESSED_REL).exists()


def test_previous_without_first_seen_columns_stops(tmp_path: Path, env: FakeApi, caplog: pytest.LogCaptureFixture) -> None:
    import pyarrow as pa

    (root(tmp_path) / "processed").mkdir(parents=True)
    pq.write_table(pa.table({"series_key": ["X"], "observation_year": [2020], "value": [1.0]}), root(tmp_path) / wb.PROCESSED_REL)
    assert wb.run(upload=False) == 1
    assert "previous processed file lacks columns" in caplog.text


def test_rule_dates() -> None:
    gdp, debt = wb.BY_CODE["NY.GDP.MKTP.KD.ZG"], wb.BY_CODE["DT.DOD.DECT.GN.ZS"]
    assert wb.rule_date(gdp, 2024) == eod_pkt_utc(date(2025, 12, 31))
    assert wb.rule_date(debt, 2024) == eod_pkt_utc(date(2026, 6, 30))
