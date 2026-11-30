"""World Bank WDI indicators for Pakistan (annual) -> dataset ``worldbank_wdi`` (stream ``macro``).

Source: World Bank Indicators API v2 (no key), World Development Indicators
(source 2). Plain HTTP through ``common.http_get`` (robots.txt, project
User-Agent, spacing, retries), not ``wbgapi``: the raw responses must be
stored exactly as received.

Each run (23 requests, 2 s apart):

1. fetches ``/v2/sources/2`` (the probe) and aborts, before any other request
   and before writing anything, unless it holds exactly one source with id 2,
   code WDI, the expected name and a ``lastupdated`` date;
2. fetches ``/v2/indicator/<code>`` for every series in ``SERIES`` and aborts,
   before any data request and before writing anything, unless the id, the
   name (exactly as in ``SERIES``) and source id 2 match;
3. fetches ``/v2/country/PAK/indicator/<code>?source=2&format=json&per_page=1000``
   for every series (all years the API has);
4. saves every response unmodified to ``raw/fetch_date=D/<run>_...json``;
5. writes parsed, unvalidated rows (values as the JSON text, unknown fields
   kept as JSON; years with a null value included) to
   ``interim/fetch_date=D/observations-<run>.parquet``;
6. validates and writes ``processed/worldbank_wdi.parquet`` (years with a
   null value are left out and counted in the run log):

   * fails on: a response that is not the API's ``[header, rows]`` shape (an
     API error message is quoted), more than one page, ``total`` different
     from the rows returned, a header source id other than 2, a row for
     another indicator or country, a year that is not four digits or is after
     the current year (PKT), a duplicate year, a non-numeric value, fewer
     than two years with a value in a series;
   * warns on: unknown field names, a header ``lastupdated`` different from
     the probe's, a first year with data different from ``first_year`` in
     ``SERIES``, missing years between the first and last year with data
     that are not in the series' ``known_gaps``, the latest year more than
     ``MAX_LAG_YEARS`` before the current year, values outside the series'
     plausible range, a non-empty ``unit`` or ``obs_status``, a non-integer
     ``decimal``;

7. compares with the previous processed file: the full list of changed,
   removed, back-filled and newly added years and status changes goes to the
   run log; warnings are one line per indicator (counts and the largest
   change); values that moved while WDI ``lastupdated`` did not change are a
   separate warning;
8. writes a run log, uploads this run's files to HF ``macro/worldbank_wdi/``
   in one commit, then writes ``backend/data_manifests/macro_worldbank_wdi.json``
   and uploads a copy.

``published_at`` (WDI has no publication date and revises history): the
later of a rule date and the first-seen date, at 23:59:59 Asia/Karachi,
stored in UTC.

* Rule date for year Y: 31 December of Y+1 (basis ``wdi_dec31_next_year``),
  or 30 June of Y+2 for the series with ``rule = RULE_JUN30_Y2`` (external
  debt and the national unemployment estimate; basis
  ``wdi_jun30_year_plus_2``).
* A (series, year) that first appears in a run after the dataset's first run
  has a known upper bound on when it became public: that run's fetch date
  (PKT). If that is later than the rule date it is used (basis
  ``wdi_first_seen_fetch_date``). ``first_seen_at``, ``first_seen_run_id``
  and ``first_seen_after_initial_run`` are carried over from the previous
  processed file, so that file must load: a failure to read it stops the
  run (unlike the other macro loaders, where the revision check is
  best-effort).

The rule bounds when a year's value first appeared, not when its current
(revised) value appeared: WDI returns the latest vintage only. Each run's
raw responses are the only vintages kept.

``is_fiscal_year``: true for the national-accounts series (GDP growth,
exports and imports % of GDP), which WDI's country note for Pakistan
designates as fiscal year ending 30 June (year 2024 = FY2023/24); null for
the others, whose period basis WDI does not state.

Run from ``backend/``::

    python -m jobs.macro_worldbank_wdi              # fetch + upload (needs HF_TOKEN)
    python -m jobs.macro_worldbank_wdi --no-upload  # local only: stage under data/macro/worldbank_wdi/
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from jobs import easydata as ed
from jobs import us_macro as um
from jobs.common import DATA_DIR, REPO_ROOT, git_info, hf_download, upload_to_hf
from jobs.easydata import PKT
from jobs.us_macro import UsMacroError

log = logging.getLogger("jobs.macro_worldbank_wdi")

STREAM = "macro"
DATASET = "worldbank_wdi"
HF_PREFIX = "macro/worldbank_wdi"
LOCAL_ROOT = DATA_DIR / "macro" / "worldbank_wdi"
PROCESSED_REL = "processed/worldbank_wdi.parquet"
SCRIPT = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()

API_BASE = "https://api.worldbank.org/v2"
SOURCE_ID = "2"
SOURCE_CODE = "WDI"
SOURCE_NAME = "World Development Indicators"
SOURCE_URL = f"{API_BASE}/sources/{SOURCE_ID}"
INDICATOR_URL = API_BASE + "/indicator/{code}"
DATA_URL = API_BASE + "/country/PAK/indicator/{code}"
SOURCE_PARAMS = {"format": "json"}
INDICATOR_PARAMS = {"format": "json"}
#: No ``date`` parameter: the API returns every year it has (1960 to the
#: latest), as in the manual download of 2026-11-28.
DATA_PARAMS = {"source": SOURCE_ID, "format": "json", "per_page": "1000"}
COUNTRY_ISO3 = "PAK"
COUNTRY_ID = "PK"
MIN_INTERVAL = 2.0  # seconds between requests; no documented limit
TIMEOUT = 60.0

RULE_DEC31_Y1 = "wdi_dec31_next_year"
RULE_JUN30_Y2 = "wdi_jun30_year_plus_2"
FIRST_SEEN_BASIS = "wdi_first_seen_fetch_date"
PUBLISHED_AT_BASES = (RULE_DEC31_Y1, RULE_JUN30_Y2, FIRST_SEEN_BASIS)

MAX_LAG_YEARS = 2  # latest year with data more than this before the current year warns


@dataclass(frozen=True)
class Series:
    code: str
    name: str  # exactly as /v2/indicator/<code> returns it (2026-11-28)
    rule: str  # RULE_DEC31_Y1 or RULE_JUN30_Y2
    is_fiscal_year: bool | None
    first_year: int  # first year with a value, manual download 2026-11-28
    low: float  # plausible range; outside warns
    high: float
    known_gaps: frozenset[int] = frozenset()  # reviewed missing years inside the span


#: The 11 series. Names, first years and gaps from the manual download of
#: 2026-11-28 (WDI lastupdated 2026-11-11); every series then ended in 2025.
SERIES: tuple[Series, ...] = (
    Series("NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)", RULE_DEC31_Y1, True, 1961, -15.0, 20.0),
    Series("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)", RULE_DEC31_Y1, None, 1960, -5.0, 50.0),
    Series("BN.CAB.XOKA.GD.ZS", "Current account balance (% of GDP)", RULE_DEC31_Y1, None, 1976, -15.0, 10.0),
    Series("FI.RES.TOTL.MO", "Total reserves in months of imports", RULE_DEC31_Y1, None, 1976, 0.0, 15.0),
    Series("NE.EXP.GNFS.ZS", "Exports of goods and services (% of GDP)", RULE_DEC31_Y1, True, 1960, 0.0, 50.0),
    Series("NE.IMP.GNFS.ZS", "Imports of goods and services (% of GDP)", RULE_DEC31_Y1, True, 1960, 0.0, 50.0),
    Series("BX.TRF.PWKR.DT.GD.ZS", "Personal remittances, received (% of GDP)", RULE_DEC31_Y1, None, 1976, 0.0, 20.0),
    Series(
        "BX.KLT.DINV.WD.GD.ZS", "Foreign direct investment, net inflows (% of GDP)", RULE_DEC31_Y1, None, 1970, -5.0, 10.0
    ),
    #: National estimate (Labour Force Surveys), not the modelled ILO series
    #: SL.UEM.TOTL.ZS, whose recent years are projections. No survey value for
    #: 2017 or 2022-2024 in the 2026-11-28 download (reviewed, Mahrukh).
    Series(
        "SL.UEM.TOTL.NE.ZS",
        "Unemployment, total (% of total labor force) (national estimate)",
        RULE_JUN30_Y2,
        None,
        1971,
        0.0,
        25.0,
        frozenset({2017, 2022, 2023, 2024}),
    ),
    #: Produced by World Bank International Debt Statistics, served under WDI.
    Series("DT.DOD.DECT.GN.ZS", "External debt stocks (% of GNI)", RULE_JUN30_Y2, None, 1970, 0.0, 150.0),
    Series(
        "DT.TDS.DECT.EX.ZS",
        "Total debt service (% of exports of goods, services and primary income)",
        RULE_JUN30_Y2,
        None,
        1976,
        0.0,
        100.0,
    ),
)
BY_CODE = {s.code: s for s in SERIES}

#: Field names of a data row and of a data page header (2026-11-28).
ROW_FIELDS = ("indicator", "country", "countryiso3code", "date", "value", "unit", "obs_status", "decimal")
HEADER_FIELDS = ("page", "pages", "per_page", "total", "sourceid", "lastupdated")

LICENCE = "Creative Commons Attribution 4.0 International (CC BY 4.0), https://datacatalog.worldbank.org/public-licenses#cc-by"
CITATION = (
    "World Bank, World Development Indicators (WDI), Pakistan, {n} annual series, {first} to {last}; "
    "WDI last updated {updated}; retrieved {retrieved} from the World Bank Indicators API "
    "(api.worldbank.org/v2). External debt series (DT.DOD.DECT.GN.ZS, DT.TDS.DECT.EX.ZS) are produced "
    "by World Bank International Debt Statistics. Licence: CC BY 4.0."
)

NOTES = (
    "World Bank Indicators API v2, World Development Indicators (source 2), Pakistan, 11 annual series "
    "(fixed table SERIES in the loader). Long format, one row per series per year with a value; years "
    "the API returns with a null value are kept in interim only and counted in the run log. "
    "Licence CC BY 4.0 (every series' metadata says CC BY-4.0). Not fetched with wbgapi. WDI returns "
    "the latest vintage only and revises history at each release; each run's raw responses are kept "
    "(append_only_snapshot), revisions against the previous run are listed in the run log and "
    "summarised per indicator in the warnings. published_at = later of the rule date (31 Dec of Y+1, "
    "basis wdi_dec31_next_year; 30 Jun of Y+2 for DT.DOD.DECT.GN.ZS, DT.TDS.DECT.EX.ZS and "
    "SL.UEM.TOTL.NE.ZS, basis wdi_jun30_year_plus_2) and, for years first seen after the dataset's "
    "first run, the fetch date (basis wdi_first_seen_fetch_date); 23:59:59 Asia/Karachi in UTC. "
    "is_fiscal_year true for the national-accounts series (Pakistan FY ends 30 June), null otherwise. "
    "manifest date_range uses year labels (1 Jan of the first year, 31 Dec of the last)."
)

_TS = pa.timestamp("s", tz="UTC")
INTERIM_SCHEMA = pa.schema(
    [
        ("requested_code", pa.string()),
        ("indicator_id", pa.string()),
        ("indicator_name", pa.string()),
        ("country_id", pa.string()),
        ("country_name", pa.string()),
        ("countryiso3code", pa.string()),
        ("date", pa.string()),
        ("value", pa.string()),  # JSON text as returned; null when the API gives null
        ("unit", pa.string()),
        ("obs_status", pa.string()),
        ("decimal", pa.string()),
        ("page_lastupdated", pa.string()),
        ("extra_fields", pa.string()),
        ("raw_file", pa.string()),
        ("run_id", pa.string()),
    ]
)
PROCESSED_SCHEMA = pa.schema(
    [
        ("series_key", pa.string()),
        ("series_name", pa.string()),
        ("country_iso3", pa.string()),
        ("observation_year", pa.int32()),
        ("value", pa.float64()),
        ("unit", pa.string()),
        ("observation_status", pa.string()),  # obs_status ("" -> null)
        ("decimal", pa.int32()),  # display decimals suggested by the API
        ("is_fiscal_year", pa.bool_()),
        ("source_last_updated", pa.date32()),  # WDI lastupdated at fetch time
        ("published_at", _TS),
        ("published_at_basis", pa.string()),
        ("published_at_rule", _TS),  # the rule date alone
        ("first_seen_at", _TS),
        ("first_seen_run_id", pa.string()),
        ("first_seen_after_initial_run", pa.bool_()),
        ("source_endpoint", pa.string()),
        ("fetched_at", _TS),
        ("raw_file", pa.string()),
        ("run_id", pa.string()),
    ]
)
PREVIOUS_COLUMNS = (
    "series_key",
    "observation_year",
    "value",
    "observation_status",
    "source_last_updated",
    "first_seen_at",
    "first_seen_run_id",
    "first_seen_after_initial_run",
)

_YEAR_RE = re.compile(r"^\d{4}$")


class WdiError(RuntimeError):
    """The run must stop."""


def _today() -> date:
    """Today in Pakistan time. A function so tests can fix the date."""
    return um.today_pkt()


def _text(v: Any) -> str | None:
    """JSON value -> text. Numbers arrive as their JSON text (parse_float/int=str)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v, sort_keys=True)
    return str(v)


def _blank(v: str | None) -> bool:
    return v is None or not v.strip()


def _load(body: bytes, what: str) -> Any:
    try:
        return json.loads(body, parse_float=str, parse_int=str)
    except ValueError:
        raise WdiError(f"{what}: response is not JSON") from None


def _pair(payload: Any, what: str) -> tuple[dict[str, Any], Any]:
    """The API's ``[header, body]`` shape. An API error (``[{"message": [...]}]``)
    is quoted."""
    if isinstance(payload, list) and payload and isinstance(payload[0], Mapping) and "message" in payload[0]:
        raise WdiError(f"{what}: API error {json.dumps(payload[0]['message'])[:300]}")
    if not (isinstance(payload, list) and len(payload) == 2 and isinstance(payload[0], Mapping)):
        shape = type(payload).__name__ + (f" of {len(payload)}" if isinstance(payload, list) else "")
        raise WdiError(f"{what}: expected [header, rows], got {shape}")
    return dict(payload[0]), payload[1]


def _parse_day(value: Any, what: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise WdiError(f"{what}: unrecognised date {value!r}") from None


def end_of_day_pkt(d: date) -> datetime:
    return um.end_of_day_pkt(d)


def rule_date(series: Series, year: int) -> datetime:
    if series.rule == RULE_JUN30_Y2:
        return end_of_day_pkt(date(year + 2, 6, 30))
    return end_of_day_pkt(date(year + 1, 12, 31))


# --------------------------------------------------------------------------
# Probe and metadata (checked before anything is written)
# --------------------------------------------------------------------------


def check_source(payload: Any) -> date:
    """WDI's ``lastupdated`` from ``/v2/sources/2``, after the shape checks."""
    _, body = _pair(payload, "probe")
    if not (isinstance(body, list) and len(body) == 1 and isinstance(body[0], Mapping)):
        raise WdiError(f"probe: expected exactly one source, got {body!r:.200}")
    src = body[0]
    got = (_text(src.get("id")), src.get("code"), src.get("name"))
    if got != (SOURCE_ID, SOURCE_CODE, SOURCE_NAME):
        raise WdiError(f"probe: source {got} != {(SOURCE_ID, SOURCE_CODE, SOURCE_NAME)}")
    if _blank(_text(src.get("lastupdated"))):
        raise WdiError("probe: source has no lastupdated")
    return _parse_day(src["lastupdated"], "probe lastupdated")


def check_indicator(payload: Any, series: Series) -> dict[str, Any]:
    what = f"{series.code} metadata"
    _, body = _pair(payload, what)
    if not (isinstance(body, list) and len(body) == 1 and isinstance(body[0], Mapping)):
        raise WdiError(f"{what}: expected exactly one indicator")
    ind = dict(body[0])
    if ind.get("id") != series.code:
        raise WdiError(f"{what}: id {ind.get('id')!r} != {series.code!r}")
    if ind.get("name") != series.name:
        raise WdiError(f"{what}: name mismatch: expected {series.name!r}, got {ind.get('name')!r}")
    source = ind.get("source")
    if not isinstance(source, Mapping) or _text(source.get("id")) != SOURCE_ID:
        raise WdiError(f"{what}: source {source!r} is not WDI (id {SOURCE_ID})")
    return ind


# --------------------------------------------------------------------------
# Interim rows
# --------------------------------------------------------------------------


def interim_rows(payload: Any, series: Series, raw_file: str, run_id: str) -> list[dict[str, Any]]:
    what = f"{series.code} data"
    header, body = _pair(payload, what)
    missing = [f for f in HEADER_FIELDS if f not in header]
    if missing:
        raise WdiError(f"{what}: header lacks {missing}; fields: {sorted(header)}")
    if _text(header["pages"]) != "1":
        raise WdiError(f"{what}: {header['pages']} pages (per_page {header['per_page']}); expected one")
    if _text(header["sourceid"]) != SOURCE_ID:
        raise WdiError(f"{what}: header sourceid {header['sourceid']!r} != {SOURCE_ID!r}")
    if not isinstance(body, list) or not all(isinstance(r, Mapping) for r in body):
        raise WdiError(f"{what}: no rows (body is {type(body).__name__})")
    if _text(header["total"]) != str(len(body)):
        raise WdiError(f"{what}: header total {header['total']} != {len(body)} rows returned")
    page_updated = _text(header["lastupdated"])
    rows = []
    for rec in body:
        ind = rec.get("indicator") if isinstance(rec.get("indicator"), Mapping) else {}
        ctry = rec.get("country") if isinstance(rec.get("country"), Mapping) else {}
        extra = {k: v for k, v in rec.items() if k not in ROW_FIELDS}
        rows.append(
            {
                "requested_code": series.code,
                "indicator_id": _text(ind.get("id")),
                "indicator_name": _text(ind.get("value")),
                "country_id": _text(ctry.get("id")),
                "country_name": _text(ctry.get("value")),
                "countryiso3code": _text(rec.get("countryiso3code")),
                "date": _text(rec.get("date")),
                "value": _text(rec.get("value")),
                "unit": _text(rec.get("unit")),
                "obs_status": _text(rec.get("obs_status")),
                "decimal": _text(rec.get("decimal")),
                "page_lastupdated": page_updated,
                "extra_fields": json.dumps(extra, sort_keys=True) if extra else None,
                "raw_file": raw_file,
                "run_id": run_id,
            }
        )
    return rows


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


def validate(
    interim: list[dict[str, Any]],
    *,
    end_date: date,
    source_last_updated: date,
    fetched_at: datetime,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    """Typed rows (years with a value only, no ``published_at`` yet), warnings
    and the per-series report."""
    warnings: list[str] = []
    by_series: dict[str, list[dict[str, Any]]] = {s.code: [] for s in SERIES}
    null_years: dict[str, list[int]] = {s.code: [] for s in SERIES}
    unknown: set[str] = set()
    units: list[str] = []
    statuses: list[str] = []
    bad_decimal: list[str] = []
    updated_mismatch: set[str] = set()
    seen: set[tuple[str, int]] = set()

    for row in interim:
        code = row["requested_code"]
        series = BY_CODE[code]
        if row["indicator_id"] != code:
            raise WdiError(f"{code} data: row for indicator {row['indicator_id']!r}")
        if (row["countryiso3code"], row["country_id"]) != (COUNTRY_ISO3, COUNTRY_ID):
            raise WdiError(f"{code} data: row for country {row['countryiso3code']!r}/{row['country_id']!r}")
        if row["date"] is None or not _YEAR_RE.match(row["date"]):
            raise WdiError(f"{code} data: date {row['date']!r} is not a four-digit year")
        year = int(row["date"])
        if year > end_date.year:
            raise WdiError(f"{code} data: year {year} is after {end_date.year}")
        if (code, year) in seen:
            raise WdiError(f"{code} data: duplicate year {year}")
        seen.add((code, year))
        if row["extra_fields"]:
            unknown |= set(json.loads(row["extra_fields"]))
        if row["page_lastupdated"] != source_last_updated.isoformat():
            updated_mismatch.add(f"{code} ({row['page_lastupdated']})")
        if row["value"] is None:
            null_years[code].append(year)
            continue
        try:
            value = ed.parse_value(row["value"])
        except ed.EasyDataError:
            raise WdiError(f"{code} data: non-numeric value {row['value']!r} for {year}") from None
        decimal: int | None = None
        if not _blank(row["decimal"]):
            try:
                decimal = int(row["decimal"])  # type: ignore[arg-type]
            except ValueError:
                bad_decimal.append(f"{code} {year} ({row['decimal']!r})")
        unit = None if _blank(row["unit"]) else row["unit"]
        status = None if _blank(row["obs_status"]) else row["obs_status"]
        if unit is not None:
            units.append(f"{code} {year} ({unit!r})")
        if status is not None:
            statuses.append(f"{code} {year} ({status!r})")
        by_series[code].append(
            {
                "series_key": code,
                "series_name": series.name,
                "country_iso3": COUNTRY_ISO3,
                "observation_year": year,
                "value": value,
                "unit": unit,
                "observation_status": status,
                "decimal": decimal,
                "is_fiscal_year": series.is_fiscal_year,
                "source_last_updated": source_last_updated,
                "source_endpoint": DATA_URL.format(code=code),
                "fetched_at": fetched_at,
                "raw_file": row["raw_file"],
                "run_id": row["run_id"],
            }
        )

    out: list[dict[str, Any]] = []
    coverage: dict[str, Any] = {}
    out_of_range: list[str] = []
    first_diff: list[str] = []
    gap_list: list[str] = []
    stale: list[str] = []
    for series in SERIES:
        rows = sorted(by_series[series.code], key=lambda r: r["observation_year"])
        if len(rows) < 2:
            raise WdiError(f"{series.code} data: {len(rows)} year(s) with a value; expected the full history")
        years = [r["observation_year"] for r in rows]
        missing = [y for y in range(years[0], years[-1] + 1) if y not in set(years)]
        new_missing = [y for y in missing if y not in series.known_gaps]
        if years[0] != series.first_year:
            first_diff.append(f"{series.code} ({years[0]}, expected {series.first_year})")
        if new_missing:
            gap_list.append(f"{series.code} {new_missing}")
        if end_date.year - years[-1] > MAX_LAG_YEARS:
            stale.append(f"{series.code} (latest {years[-1]})")
        for r in rows:
            if not series.low <= r["value"] <= series.high:
                out_of_range.append(f"{series.code} {r['observation_year']} ({r['value']:g}, range {series.low:g} to {series.high:g})")
        coverage[series.code] = {
            "first_year": years[0],
            "last_year": years[-1],
            "years_with_value": len(rows),
            "years_null": len(null_years[series.code]),
            "missing_years_inside_span": missing,
            "known_gaps": sorted(series.known_gaps),
        }
        out.extend(rows)

    if unknown:
        warnings.append(f"unknown field names in data rows (kept in interim extra_fields): {sorted(unknown)}")
    um.warn_list(warnings, f"data page lastupdated different from the probe's ({source_last_updated})", sorted(updated_mismatch))
    um.warn_list(warnings, "first year with data different from SERIES first_year", first_diff)
    um.warn_list(warnings, "missing years inside a series' span, not in known_gaps", gap_list)
    um.warn_list(warnings, f"latest year more than {MAX_LAG_YEARS} years before {end_date.year}", stale)
    um.warn_list(warnings, "value(s) outside the series' plausible range", out_of_range)
    um.warn_list(warnings, "non-empty unit(s)", units)
    um.warn_list(warnings, "non-empty obs_status", statuses)
    um.warn_list(warnings, "non-integer decimal(s)", bad_decimal)
    report = {
        "rows": len(out),
        "coverage": coverage,
        "out_of_range": out_of_range,
        "units": units,
        "obs_status": statuses,
        "unknown_fields": sorted(unknown),
        "page_lastupdated_mismatch": sorted(updated_mismatch),
    }
    return out, warnings, report


# --------------------------------------------------------------------------
# Previous run: first-seen dates, published_at, revisions
# --------------------------------------------------------------------------


def load_previous(*, upload: bool) -> pa.Table | None:
    """The previous processed table (HF when uploading, else local disk), or
    ``None`` if there is none. Any failure to read an existing file stops the
    run: first-seen dates depend on it."""
    try:
        if upload:
            remote = hf_download(f"{HF_PREFIX}/{PROCESSED_REL}")
            table = None if remote is None else pq.read_table(remote)
        else:
            local = LOCAL_ROOT / PROCESSED_REL
            table = pq.read_table(local) if local.is_file() else None
    except Exception as exc:  # noqa: BLE001 - reported and the run stops
        raise WdiError(
            f"could not load the previous processed file ({type(exc).__name__}: {exc}); "
            "first_seen_at depends on it, so the run stops"
        ) from None
    if table is not None:
        missing = [c for c in PREVIOUS_COLUMNS if c not in table.column_names]
        if missing:
            raise WdiError(f"previous processed file lacks columns {missing}")
    return table


def apply_first_seen(
    rows: list[dict[str, Any]], previous: pa.Table | None, *, fetched_at: datetime, run_id: str
) -> None:
    """Set first-seen fields and ``published_at`` on ``rows`` in place."""
    prev: dict[tuple[str, int], dict[str, Any]] = {}
    if previous is not None:
        cols = ["series_key", "observation_year", "first_seen_at", "first_seen_run_id", "first_seen_after_initial_run"]
        prev = {(r["series_key"], r["observation_year"]): r for r in previous.select(cols).to_pylist()}
    for r in rows:
        p = prev.get((r["series_key"], r["observation_year"]))
        if p is not None:
            r["first_seen_at"] = p["first_seen_at"]
            r["first_seen_run_id"] = p["first_seen_run_id"]
            r["first_seen_after_initial_run"] = bool(p["first_seen_after_initial_run"])
        else:
            r["first_seen_at"] = fetched_at
            r["first_seen_run_id"] = run_id
            r["first_seen_after_initial_run"] = previous is not None
        series = BY_CODE[r["series_key"]]
        rule = rule_date(series, r["observation_year"])
        r["published_at_rule"] = rule
        published, basis = rule, series.rule
        if r["first_seen_after_initial_run"]:
            seen = end_of_day_pkt(r["first_seen_at"].astimezone(PKT).date())
            if seen > rule:
                published, basis = seen, FIRST_SEEN_BASIS
        r["published_at"] = published
        r["published_at_basis"] = basis


def _num(v: float | None) -> str:
    return "null" if v is None else f"{v:.6g}"


def diff_previous(
    previous: pa.Table | None, rows: list[dict[str, Any]], *, source_last_updated: date
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """(summary for the manifest, full lists for the run log, warnings).

    Warnings are one line per indicator with changed, removed, back-filled
    or status-changed years, plus a separate warning when anything moved
    while WDI ``lastupdated`` did not change. New years after the previous
    latest year are listed in the run log only."""
    if previous is None:
        return {"previous": None}, {"previous": None}, []
    cols = ["series_key", "observation_year", "value", "observation_status", "source_last_updated"]
    prev_rows = previous.select(cols).to_pylist()
    prev = {(r["series_key"], r["observation_year"]): r for r in prev_rows}
    prev_updated = max((r["source_last_updated"] for r in prev_rows if r["source_last_updated"] is not None), default=None)
    prev_max: dict[str, int] = {}
    for code, year in prev:
        prev_max[code] = max(prev_max.get(code, year), year)
    cur = {(r["series_key"], r["observation_year"]): r for r in rows}

    per: dict[str, dict[str, list[Any]]] = {}

    def bucket(code: str) -> dict[str, list[Any]]:
        return per.setdefault(code, {"changed": [], "removed": [], "added": [], "backfilled": [], "status_changed": []})

    for key in sorted(prev.keys() & cur.keys()):
        p, c = prev[key], cur[key]
        if p["value"] != c["value"]:
            change = None if p["value"] is None or c["value"] is None else c["value"] - p["value"]
            bucket(key[0])["changed"].append(
                {"year": key[1], "previous": p["value"], "current": c["value"], "change": change}
            )
        elif p["observation_status"] != c["observation_status"]:
            bucket(key[0])["status_changed"].append(
                {"year": key[1], "previous": p["observation_status"], "current": c["observation_status"]}
            )
    for key in sorted(prev.keys() - cur.keys()):
        bucket(key[0])["removed"].append({"year": key[1], "previous": prev[key]["value"]})
    for key in sorted(cur.keys() - prev.keys()):
        kind = "backfilled" if key[1] <= prev_max.get(key[0], -1) else "added"
        bucket(key[0])[kind].append({"year": key[1], "current": cur[key]["value"]})

    warnings: list[str] = []
    totals = {k: 0 for k in ("changed", "removed", "added", "backfilled", "status_changed")}
    for code in [s.code for s in SERIES if s.code in per]:
        b = per[code]
        for k in totals:
            totals[k] += len(b[k])
        parts = []
        if b["changed"]:
            measurable = [c for c in b["changed"] if c["change"] is not None]
            big = max(measurable, key=lambda c: abs(c["change"])) if measurable else b["changed"][0]
            delta = "" if big["change"] is None else f", {big['change']:+.6g}"
            parts.append(
                f"{len(b['changed'])} revised (largest {big['year']}: {_num(big['previous'])} -> {_num(big['current'])}{delta})"
            )
        if b["removed"]:
            parts.append(f"{len(b['removed'])} removed")
        if b["backfilled"]:
            parts.append(f"{len(b['backfilled'])} back-filled")
        if b["status_changed"]:
            parts.append(f"{len(b['status_changed'])} status change(s)")
        if parts:
            warnings.append(f"{code} since previous run: " + "; ".join(parts) + " (full list in run log)")
    moved = sum(totals.values())
    if moved and prev_updated == source_last_updated:
        warnings.append(
            f"values moved since previous run ({moved} change(s)) but WDI lastupdated did not change "
            f"({source_last_updated}); check the raw responses"
        )
    if prev_updated is not None and source_last_updated < prev_updated:
        warnings.append(f"WDI lastupdated went back from {prev_updated} to {source_last_updated}")
    summary = {
        "previous": "loaded",
        "previous_source_last_updated": None if prev_updated is None else prev_updated.isoformat(),
        **totals,
    }
    return summary, {"previous": "loaded", "by_series": per}, warnings


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


def run(*, upload: bool) -> int:
    try:
        return _run(upload=upload)
    except (WdiError, UsMacroError, ed.EasyDataError) as exc:
        log.error("%s", exc)
        return 1


def _get(url: str, params: Mapping[str, str], what: str) -> Any:
    return um.get(url, params, what=what, min_interval=MIN_INTERVAL, timeout=TIMEOUT)


def _run(*, upload: bool) -> int:
    fetched_at = datetime.now(UTC).replace(microsecond=0)
    run_id = fetched_at.strftime("%Y%m%dT%H%M%SZ")
    fetch_date = fetched_at.date().isoformat()
    end_date = _today()
    warnings: list[str] = []

    # 1. Probe.
    source_resp = _get(SOURCE_URL, SOURCE_PARAMS, "WDI source probe")
    source_last_updated = check_source(_load(source_resp.content, "probe"))
    log.info("probe: WDI lastupdated %s", source_last_updated)

    # 2. Indicator metadata, all checked before any data request.
    meta_resp: dict[str, Any] = {}
    meta: dict[str, dict[str, Any]] = {}
    for s in SERIES:
        resp = _get(INDICATOR_URL.format(code=s.code), INDICATOR_PARAMS, f"{s.code} metadata")
        meta[s.code] = check_indicator(_load(resp.content, f"{s.code} metadata"), s)
        meta_resp[s.code] = resp

    # 3. Data.
    data_resp = {s.code: _get(DATA_URL.format(code=s.code), DATA_PARAMS, f"{s.code} data") for s in SERIES}

    # 4. Raw, unmodified.
    raw_dir = LOCAL_ROOT / "raw" / f"fetch_date={fetch_date}"
    run_files: list[Path] = [ed.write_new(raw_dir / f"{run_id}_wdi_source_{SOURCE_ID}.json", source_resp.content)]
    data_rel: dict[str, str] = {}
    for s in SERIES:
        run_files.append(ed.write_new(raw_dir / f"{run_id}_{s.code}_meta.json", meta_resp[s.code].content))
        data_path = ed.write_new(raw_dir / f"{run_id}_{s.code}_data.json", data_resp[s.code].content)
        run_files.append(data_path)
        data_rel[s.code] = data_path.relative_to(LOCAL_ROOT).as_posix()

    # 5. Interim (shape failures stop the run after the raw files are kept).
    interim: list[dict[str, Any]] = []
    for s in SERIES:
        interim += interim_rows(_load(data_resp[s.code].content, f"{s.code} data"), s, data_rel[s.code], run_id)
    run_files.append(
        ed.write_table(
            pa.Table.from_pylist(interim, schema=INTERIM_SCHEMA),
            LOCAL_ROOT / "interim" / f"fetch_date={fetch_date}" / f"observations-{run_id}.parquet",
        )
    )

    # 6. Validate.
    processed, check_warnings, report = validate(
        interim, end_date=end_date, source_last_updated=source_last_updated, fetched_at=fetched_at
    )
    warnings += check_warnings

    # 7. First seen, published_at, revisions.
    previous = load_previous(upload=upload)
    apply_first_seen(processed, previous, fetched_at=fetched_at, run_id=run_id)
    revisions, revision_details, revision_warnings = diff_previous(
        previous, processed, source_last_updated=source_last_updated
    )
    warnings += revision_warnings
    run_files.append(ed.write_table(pa.Table.from_pylist(processed, schema=PROCESSED_SCHEMA), LOCAL_ROOT / PROCESSED_REL))

    # 8. Run log.
    first_year = min(r["observation_year"] for r in processed)
    last_year = max(r["observation_year"] for r in processed)
    citation = CITATION.format(
        n=len(SERIES),
        first=first_year,
        last=last_year,
        updated=source_last_updated.isoformat(),
        retrieved=fetched_at.strftime("%d-%b-%Y"),
    )
    rows_per_series = {s.code: report["coverage"][s.code]["years_with_value"] for s in SERIES}
    basis_counts: dict[str, int] = {}
    for r in processed:
        basis_counts[r["published_at_basis"]] = basis_counts.get(r["published_at_basis"], 0) + 1
    series_table = [
        {
            "code": s.code,
            "name": s.name,
            "source_organization": meta[s.code].get("sourceOrganization"),
            "published_at_rule": s.rule,
            "is_fiscal_year": s.is_fiscal_year,
        }
        for s in SERIES
    ]
    summary: dict[str, Any] = {
        "run_id": run_id,
        "fetched_at": fetched_at.isoformat().replace("+00:00", "Z"),
        "end_date": end_date.isoformat(),
        "git": git_info(),
        "source_last_updated": source_last_updated.isoformat(),
        "requests": {
            "probe": {"url": SOURCE_URL, "params": SOURCE_PARAMS, "http_status": source_resp.status, "bytes": len(source_resp.content)},
            "indicators": {s.code: {"http_status": meta_resp[s.code].status} for s in SERIES},
            "data": {
                s.code: {"url": DATA_URL.format(code=s.code), "params": DATA_PARAMS, "http_status": data_resp[s.code].status,
                         "bytes": len(data_resp[s.code].content)}
                for s in SERIES
            },
        },
        "series": series_table,
        "rows": len(processed),
        "rows_per_series": rows_per_series,
        "published_at_basis_counts": basis_counts,
        "checks": report,
        "revisions": revisions,
        "revision_details": revision_details,
        "published_at_basis": list(PUBLISHED_AT_BASES),
        "citation": citation,
        "licence": LICENCE,
        "warnings": warnings,
    }
    run_files.append(
        ed.write_new(
            LOCAL_ROOT / "runs" / f"fetch_date={fetch_date}" / f"run-{run_id}.json",
            (json.dumps(summary, indent=2, default=str) + "\n").encode(),
        )
    )
    for w in warnings:
        log.warning("%s", w)

    # 9. Upload, manifest.
    exit_code = ed.finish_run(
        key="",
        upload=upload,
        stream=STREAM,
        dataset=DATASET,
        local_root=LOCAL_ROOT,
        hf_prefix=HF_PREFIX,
        run_id=run_id,
        run_files=run_files,
        source=f"World Bank Indicators API <{API_BASE}>, World Development Indicators (source {SOURCE_ID}), Pakistan",
        row_count=len(processed),
        date_range=(date(first_year, 1, 1), date(last_year, 12, 31)),
        notes=NOTES,
        extra={
            "rows_per_series": rows_per_series,
            "coverage": report["coverage"],
            "series": series_table,
            "source_last_updated": source_last_updated.isoformat(),
            "published_at_basis": list(PUBLISHED_AT_BASES),
            "citation": citation,
            "licence": LICENCE,
            "last_run": {
                k: v for k, v in summary.items() if k not in ("warnings", "checks", "revision_details", "series")
            },
        },
        warnings=warnings,
        script=SCRIPT,
        uploader=upload_to_hf,
        job_log=log,
    )
    log.info("%s; %d warning(s); exit code %d", ed.rows_summary(rows_per_series), len(warnings), exit_code)
    return exit_code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--no-upload", action="store_true", help="stage under data/macro/worldbank_wdi/ only; no HF_TOKEN needed"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run(upload=not args.no_upload)


if __name__ == "__main__":
    sys.exit(main())
