"""Load point-in-time macro indicators from processed parquet files."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
from pydantic import AwareDatetime

from app.schemas.common import SourceCitation
from app.schemas.macro import MacroIndicator

log = logging.getLogger(__name__)

_FILES = (
    "brent",
    "fx",
    "inflation",
    "money_supply",
    "reserves",
    "tbill_auctions",
    "us_dollar_index",
    "us_effr",
    "us_treasury_yields",
)
_CONSTANT_DATASET = {
    "brent",
    "us_dollar_index",
    "us_effr",
    "us_treasury_yields",
}


def _utc(value: datetime, column: str, path: Path) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{path}: {column} must be timezone-aware")
    return value.astimezone(UTC)


def _observation_date(row: dict[str, object], dataset: str) -> date:
    if dataset == "brent":
        month = row["observation_month"]
        if not isinstance(month, date):
            raise ValueError("brent observation_month must be a date")
        # Brent observations are monthly; represent each month by its first day.
        return date(month.year, month.month, 1)
    observed = row["observation_date"]
    if not isinstance(observed, date):
        raise ValueError(f"{dataset} observation_date must be a date")
    return observed


def load_macro_indicators(
    as_of: AwareDatetime, *, data_root: Path
) -> tuple[list[MacroIndicator], list[SourceCitation]]:
    """Load each series' latest eligible observation and its matching citation.

    Counts are reported in the module logger. ``data_root`` points to
    ``data/macro``; World Bank data is intentionally not read.
    """
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    cutoff = as_of.astimezone(UTC)
    skipped_null_unit = 0
    skipped_null_value = 0
    files_missing = 0
    selected: list[tuple[str, str, dict[str, object], datetime, date, str, datetime]] = []

    for folder in _FILES:
        path = data_root / folder / "processed" / f"{folder}.parquet"
        if not path.is_file():
            files_missing += 1
            log.warning("macro parquet missing: %s", path)
            continue

        table = pq.read_table(path)
        rows: list[dict[str, object]] = table.to_pylist()
        time_column = "retrieved_at" if folder == "brent" else "fetched_at"
        winners: dict[str, tuple[dict[str, object], datetime, date, str, str]] = {}
        for row in rows:
            published_value = row["published_at"]
            if published_value is None:
                continue
            published_at = _utc(published_value, "published_at", path)  # type: ignore[arg-type]
            if published_at > cutoff:
                continue

            series_key = row["series_key"]
            if not isinstance(series_key, str):
                raise ValueError(f"{path}: series_key must be a string")
            if "series_name" in row:
                indicator_name = row["series_name"]
            elif "name" in row:
                indicator_name = row["name"]
            else:
                raise ValueError(f"{path}: no series_name or name column")
            if not isinstance(indicator_name, str):
                raise ValueError(f"{path}: indicator name must be a string")

            dataset_value = row.get("dataset_name")
            if folder in _CONSTANT_DATASET:
                dataset = folder
            elif isinstance(dataset_value, str) and dataset_value:
                dataset = dataset_value
            else:
                raise ValueError(f"{path}: dataset_name is missing")

            observed = _observation_date(row, folder)
            previous = winners.get(series_key)
            if previous is None or (published_at, observed) > (previous[1], previous[2]):
                winners[series_key] = (
                    row,
                    published_at,
                    observed,
                    indicator_name,
                    dataset,
                )

        for series_key, (
            row,
            published_at,
            observed,
            indicator_name,
            dataset,
        ) in winners.items():
            if row.get("unit") is None:
                skipped_null_unit += 1
                continue
            if row.get("value") is None:
                skipped_null_value += 1
                continue
            fetched_value = row[time_column]
            if not isinstance(fetched_value, datetime):
                raise ValueError(f"{path}: {time_column} must contain datetimes")
            fetched_at = _utc(fetched_value, time_column, path)
            selected.append(
                (
                    dataset,
                    series_key,
                    row,
                    published_at,
                    observed,
                    indicator_name,
                    fetched_at,
                )
            )

    selected.sort(key=lambda item: (item[0], item[1]))
    indicators: list[MacroIndicator] = []
    citations: list[SourceCitation] = []
    for dataset, series_key, row, published_at, observed, indicator_name, fetched_at in selected:
        citation_id = f"{dataset}:{series_key}:{observed.isoformat()}"
        indicator = MacroIndicator(
            indicator_name=indicator_name,
            value=Decimal(str(row["value"])),
            unit=row["unit"],
            dataset=dataset,
            series_key=series_key,
            observation_date=observed,
            published_at=published_at,
            source_citation_id=citation_id,
        )
        citation = SourceCitation(
            source_id=citation_id,
            source_name=dataset,
            retrieved_at=fetched_at,
            published_at=published_at,
        )
        indicators.append(indicator)
        citations.append(citation)

    loaded = len(indicators)
    log.info("macro indicators loaded: %d", loaded)
    log.info("macro indicators skipped_null_unit: %d", skipped_null_unit)
    log.info("macro indicators skipped_null_value: %d", skipped_null_value)
    log.info("macro indicator files_missing: %d", files_missing)
    return indicators, citations
