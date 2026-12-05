"""Load and validate the versioned PSX universe file (Rule 10).

Reads only the committed universe YAML. No market data, no network, no model.
Field names follow ``backend/universe/psx_v1.yaml`` and
``backend/universe/validate_universe.py``. ``historical_companies`` is not
loaded: those tickers are not investable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

DEFAULT_UNIVERSE_PATH = Path(__file__).resolve().parents[2] / "universe" / "psx_v1.yaml"
CASH_TICKER = "CASH"
EQUITY_FIELDS = (
    "ticker",
    "name",
    "sector",
    "board_lot",
    "listed_from",
    "listed_to",
    "data_available",
)


class UniverseError(ValueError):
    """The universe file is missing, malformed or breaks a validation rule."""


@dataclass(frozen=True)
class Equity:
    ticker: str
    name: str
    sector: str
    board_lot: int | None
    listed_from: date | None
    listed_to: date | None
    data_available: bool


@dataclass(frozen=True)
class CashEntry:
    ticker: str


@dataclass(frozen=True)
class Universe:
    version: str | None
    equities: tuple[Equity, ...]
    cash: CashEntry

    def tickers(self) -> tuple[str, ...]:
        """Equity tickers in file order. CASH is not included."""
        return tuple(equity.ticker for equity in self.equities)

    def sectors(self) -> tuple[str, ...]:
        """Distinct sectors in order of first appearance."""
        return tuple(dict.fromkeys(equity.sector for equity in self.equities))

    def equities_in_sector(self, sector: str) -> tuple[Equity, ...]:
        if sector not in self.sectors():
            raise UniverseError(f"unknown sector: {sector!r}")
        return tuple(equity for equity in self.equities if equity.sector == sector)

    def eligible_at(self, as_of: date) -> tuple[Equity, ...]:
        """Equities tradeable on ``as_of``. A null listing date is no restriction."""
        return tuple(
            equity
            for equity in self.equities
            if (equity.listed_from is None or equity.listed_from <= as_of)
            and (equity.listed_to is None or equity.listed_to >= as_of)
        )


def load_universe(path: Path | str = DEFAULT_UNIVERSE_PATH) -> Universe:
    """Load the universe YAML and validate it; raise ``UniverseError`` if invalid."""
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UniverseError(f"cannot read universe file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UniverseError(f"{path}: document must be a YAML mapping")

    version = data.get("version")
    if version is not None and not isinstance(version, str):
        raise UniverseError(f"{path}: version must be a string")

    equities = _parse_equities(data.get("companies"), path)
    cash = _parse_cash(data.get("cash"), path)
    return Universe(version=version, equities=equities, cash=cash)


def _parse_equities(rows: Any, path: Path) -> tuple[Equity, ...]:
    if not isinstance(rows, list) or not rows:
        raise UniverseError(f"{path}: 'companies' must be a non-empty list")
    equities: list[Equity] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"{path}: companies[{index}]"
        if not isinstance(row, dict):
            raise UniverseError(f"{where} must be a mapping")
        missing = [field for field in EQUITY_FIELDS if field not in row]
        if missing:
            raise UniverseError(f"{where} missing fields: {', '.join(missing)}")
        ticker = row["ticker"]
        if not isinstance(ticker, str) or not ticker.strip():
            raise UniverseError(f"{where}: ticker must be a non-empty string")
        if ticker == CASH_TICKER:
            raise UniverseError(f"{where}: an equity may not be named {CASH_TICKER}")
        if ticker in seen:
            raise UniverseError(f"{where}: duplicate ticker {ticker}")
        seen.add(ticker)
        sector = row["sector"]
        if not isinstance(sector, str) or not sector.strip():
            raise UniverseError(f"{where} ({ticker}): sector is required")
        name = row["name"]
        if not isinstance(name, str) or not name.strip():
            raise UniverseError(f"{where} ({ticker}): name is required")
        board_lot = row["board_lot"]
        if board_lot is not None and (
            isinstance(board_lot, bool) or not isinstance(board_lot, int) or board_lot <= 0
        ):
            raise UniverseError(f"{where} ({ticker}): board_lot must be a positive integer or null")
        data_available = row["data_available"]
        if not isinstance(data_available, bool):
            raise UniverseError(f"{where} ({ticker}): data_available must be true or false")
        equities.append(
            Equity(
                ticker=ticker,
                name=name,
                sector=sector,
                board_lot=board_lot,
                listed_from=_parse_date(row["listed_from"], f"{where} ({ticker}).listed_from"),
                listed_to=_parse_date(row["listed_to"], f"{where} ({ticker}).listed_to"),
                data_available=data_available,
            )
        )
    return tuple(equities)


def _parse_cash(value: Any, path: Path) -> CashEntry:
    entries = value if isinstance(value, list) else [] if value is None else [value]
    if len(entries) != 1:
        raise UniverseError(f"{path}: exactly one CASH entry is required, found {len(entries)}")
    entry = entries[0]
    if not isinstance(entry, dict) or entry.get("ticker") != CASH_TICKER:
        raise UniverseError(f"{path}: the cash entry must have ticker {CASH_TICKER}")
    return CashEntry(ticker=CASH_TICKER)


def _parse_date(value: Any, where: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise UniverseError(f"{where} must be an ISO date (YYYY-MM-DD) or null")
