"""Board-lot share quantities (Rule 3). Pure integer arithmetic.

All money is integer paisa (PKR x 100). No float, no model, no network.

- A buy is floor(amount / price) whole shares, rounded down to a multiple of
  the board lot when the universe file sets one.
- A reduction rounds the number of shares SOLD down to a multiple of the
  board lot, so an odd lot stays held. Selling the whole holding is always
  allowed, odd lot included.
- A null board_lot is no restriction beyond whole shares.
- No minimum order size is defined anywhere, so none is applied.
"""

from __future__ import annotations

from collections.abc import Iterable

from .universe import Equity

NULL_LOT_NOTE = "board_lot is null in the universe file: no restriction, whole shares only"
NO_MINIMUM_ORDER_NOTE = "no minimum order size is defined, none applied"


class BoardLotError(ValueError):
    """An invalid amount, price, quantity or board lot."""


def buy_quantity(amount_paisa: int, price_paisa: int, board_lot: int | None) -> int:
    """Most shares ``amount_paisa`` buys at ``price_paisa``, in whole board lots."""
    _check_int("amount_paisa", amount_paisa, minimum=0)
    _check_int("price_paisa", price_paisa, minimum=1)
    _check_lot(board_lot)
    shares = amount_paisa // price_paisa
    if board_lot is not None:
        shares -= shares % board_lot
    return shares


def sell_quantity(held: int, wanted_to_sell: int, board_lot: int | None) -> int:
    """Shares actually sold when ``wanted_to_sell`` of ``held`` are wanted.

    Wanting the whole holding (or more) sells the whole holding. Otherwise the
    sold quantity is rounded down to a multiple of ``board_lot``.
    """
    _check_int("held", held, minimum=0)
    _check_int("wanted_to_sell", wanted_to_sell, minimum=0)
    _check_lot(board_lot)
    if wanted_to_sell >= held:
        return held
    if board_lot is None:
        return wanted_to_sell
    return wanted_to_sell - wanted_to_sell % board_lot


def lot_notes(equities: Iterable[Equity]) -> tuple[str, ...]:
    """Plain-English notes on the lot rules applied to ``equities``."""
    notes: list[str] = []
    if any(equity.board_lot is None for equity in equities):
        notes.append(NULL_LOT_NOTE)
    notes.append(NO_MINIMUM_ORDER_NOTE)
    return tuple(notes)


def _check_int(name: str, value: object, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise BoardLotError(f"{name} must be an int, got {type(value).__name__}")
    if value < minimum:
        raise BoardLotError(f"{name} must be >= {minimum}, got {value}")


def _check_lot(board_lot: object) -> None:
    if board_lot is None:
        return
    if isinstance(board_lot, bool) or not isinstance(board_lot, int) or board_lot <= 0:
        raise BoardLotError(f"board_lot must be a positive int or None, got {board_lot!r}")
