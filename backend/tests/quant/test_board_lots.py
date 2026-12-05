from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.board_lots import (  # noqa: E402  (needs the sys.path line above)
    NO_MINIMUM_ORDER_NOTE,
    NULL_LOT_NOTE,
    BoardLotError,
    buy_quantity,
    lot_notes,
    sell_quantity,
)
from app.quant.universe import Equity, load_universe  # noqa: E402

PRICE = 25_000  # PKR 250.00
AMOUNT = 1_000_000  # PKR 10,000.00


def _equity(ticker: str, board_lot: int | None) -> Equity:
    return Equity(
        ticker=ticker,
        name=f"{ticker} synthetic",
        sector="Cement",
        board_lot=board_lot,
        listed_from=None,
        listed_to=None,
        data_available=True,
    )


def test_whole_shares_without_lot() -> None:
    assert buy_quantity(AMOUNT, PRICE, None) == 40


def test_lot_larger_than_affordable_buys_nothing() -> None:
    assert buy_quantity(AMOUNT, PRICE, 500) == 0


def test_lot_that_divides_quantity() -> None:
    assert buy_quantity(AMOUNT, PRICE, 10) == 40


def test_lot_rounds_down() -> None:
    assert buy_quantity(AMOUNT, PRICE, 15) == 30


def test_null_lot_gives_whole_shares_and_note() -> None:
    assert buy_quantity(AMOUNT + 24_999, PRICE, None) == 40
    notes = lot_notes([_equity("AAA", None), _equity("BBB", 100)])
    assert notes == (NULL_LOT_NOTE, NO_MINIMUM_ORDER_NOTE)


def test_no_null_lot_gives_only_minimum_order_note() -> None:
    assert lot_notes([_equity("AAA", 100)]) == (NO_MINIMUM_ORDER_NOTE,)


def test_real_universe_has_null_lots_note() -> None:
    assert NULL_LOT_NOTE in lot_notes(load_universe().equities)


def test_reduction_keeps_odd_lot() -> None:
    # 130 held, lot 100: wanting to sell 120 sells 100 and keeps 30.
    assert sell_quantity(130, 120, 100) == 100
    assert sell_quantity(130, 50, 100) == 0


def test_selling_everything_is_always_allowed() -> None:
    assert sell_quantity(130, 130, 100) == 130
    assert sell_quantity(130, 1000, 100) == 130
    assert sell_quantity(7, 7, 500) == 7


def test_reduction_without_lot_sells_what_is_wanted() -> None:
    assert sell_quantity(130, 17, None) == 17


@pytest.mark.parametrize(
    ("amount", "price", "lot"),
    [
        (AMOUNT, 0, None),
        (AMOUNT, -1, None),
        (-1, PRICE, None),
        (AMOUNT, PRICE, 0),
        (AMOUNT, PRICE, -10),
        (AMOUNT, PRICE, True),
        (1.5, PRICE, None),
        (AMOUNT, 250.0, None),
    ],
)
def test_buy_rejects_bad_input(amount: object, price: object, lot: object) -> None:
    with pytest.raises(BoardLotError):
        buy_quantity(amount, price, lot)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("held", "wanted", "lot"),
    [(-1, 0, None), (10, -1, None), (10, 5, 0), (10, 5, 2.0)],
)
def test_sell_rejects_bad_input(held: object, wanted: object, lot: object) -> None:
    with pytest.raises(BoardLotError):
        sell_quantity(held, wanted, lot)  # type: ignore[arg-type]
