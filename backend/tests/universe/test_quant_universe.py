from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.universe import Universe, UniverseError, load_universe  # noqa: E402  (needs the sys.path line above)


def _company(ticker: str, sector: str, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "ticker": ticker,
        "name": f"{ticker} Limited",
        "sector": sector,
        "board_lot": None,
        "listed_from": None,
        "listed_to": None,
        "data_available": True,
    }
    row.update(overrides)
    return row


def _write(tmp_path: Path, data: dict[str, object]) -> Path:
    path = tmp_path / "universe.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_committed_universe_loads() -> None:
    universe = load_universe()

    assert isinstance(universe, Universe)
    assert universe.version == "psx_v1"
    assert len(universe.equities) == 18
    assert len(universe.tickers()) == len(set(universe.tickers())) == 18
    assert len(universe.sectors()) == 6
    for sector in universe.sectors():
        assert len(universe.equities_in_sector(sector)) == 3
    assert universe.cash.ticker == "CASH"
    assert "CASH" not in universe.tickers()
    assert "ENGRO" not in universe.tickers()


def test_universe_is_immutable() -> None:
    universe = load_universe()

    with pytest.raises(FrozenInstanceError):
        universe.version = "other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        universe.equities[0].sector = "Cement"  # type: ignore[misc]


def test_null_listing_dates_make_every_equity_eligible() -> None:
    universe = load_universe()

    assert universe.eligible_at(date(2015, 1, 1)) == universe.equities
    assert universe.eligible_at(date(2026, 12, 3)) == universe.equities


def test_listing_dates_filter_eligibility(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": "test",
            "companies": [
                _company("OLD", "Cement", listed_to="2020-06-30"),
                _company("NEW", "Cement", listed_from="2019-01-01"),
                _company("ALWAYS", "Textile"),
                _company("WINDOW", "Textile", listed_from="2018-01-01", listed_to="2018-12-31"),
            ],
            "cash": {"ticker": "CASH"},
        },
    )
    universe = load_universe(path)

    def eligible(on: date) -> set[str]:
        return {equity.ticker for equity in universe.eligible_at(on)}

    assert eligible(date(2017, 12, 31)) == {"OLD", "ALWAYS"}
    assert eligible(date(2018, 1, 1)) == {"OLD", "ALWAYS", "WINDOW"}
    assert eligible(date(2019, 1, 1)) == {"OLD", "NEW", "ALWAYS"}
    assert eligible(date(2020, 6, 30)) == {"OLD", "NEW", "ALWAYS"}
    assert eligible(date(2020, 7, 1)) == {"NEW", "ALWAYS"}


def test_duplicate_ticker_raises(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "companies": [_company("HBL", "Commercial Banks"), _company("HBL", "Commercial Banks")],
            "cash": {"ticker": "CASH"},
        },
    )

    with pytest.raises(UniverseError, match="duplicate ticker HBL"):
        load_universe(path)


def test_missing_cash_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, {"companies": [_company("HBL", "Commercial Banks")]})

    with pytest.raises(UniverseError, match="exactly one CASH"):
        load_universe(path)


def test_equity_named_cash_raises(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {"companies": [_company("CASH", "Cement")], "cash": {"ticker": "CASH"}},
    )

    with pytest.raises(UniverseError, match="may not be named CASH"):
        load_universe(path)


def test_equity_without_sector_raises(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {"companies": [_company("HBL", None)], "cash": {"ticker": "CASH"}},
    )

    with pytest.raises(UniverseError, match="sector is required"):
        load_universe(path)
