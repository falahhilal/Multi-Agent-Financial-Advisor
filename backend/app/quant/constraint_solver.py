"""Deterministic rebalance of existing holdings toward target weights (Rule 3).

Rules v1, author judgment (not from the proposal; open to team review).
All money is integer paisa (PKR x 100); weights are integer hundredths of a
percent (bp of the portfolio, 10000 = 100%). Int and Decimal only, no float,
no model, no network. Same input, same output: the result does not depend on
the order of ``holdings``.

1. total = sum(quantity x price) over holdings + investable capital.
2. target[t] = floor(target_bp[t] x total / 10000). A held ticker that is
   missing from the target gets target 0. A ticker that is not in the
   universe, or not tradeable at ``as_of`` (listed_from / listed_to), gets
   no target at all.
3. must_keep: target = max(target, current value).
4. A held ticker not in the universe, or not tradeable at ``as_of``, cannot
   appear in the output (Rule 10): it is sold in full. If it is must_keep,
   a ``ConstraintConflict`` is recorded.
5. A ticker with no holding and no price in ``prices_paisa`` cannot be
   bought: its target money stays in CASH, with a note naming it.
6. Hard caps always win, in this order: single stock, then each sector, then
   total equity against min(max_equity_pct, 100 - min_liquidity_pct). A
   sector or equity cut takes money first from stocks that are not
   must_keep, then from must_keep stocks' value above their current value,
   and only then from must_keep stocks below their current value; each tier
   is cut in proportion to what it can give. Every cut of a must_keep stock
   below its current value is a ``ConstraintConflict``. Never silent.
7. Shares: a buy uses ``buy_quantity``; a reduction sells at least enough to
   get to or under the target, rounded UP to a whole board lot (or the whole
   holding), via ``sell_quantity``. A stock's value never ends above its
   target. Action from current vs final quantity: buy / hold / reduce /
   sell. A stock with no holding and quantity 0 gets no action.
8. value = quantity x price. Stock weight = floor(value x 10000 / total);
   CASH weight = 10000 minus the stock weights. Stock amount = value; CASH
   amount = total minus the stock values. Both sum exactly.
9. Every cap and both totals are re-checked before returning; any failure
   raises ``SolverError``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Literal

from ..schemas.risk_profiler import RiskConstraints
from .board_lots import buy_quantity, lot_notes, sell_quantity
from .universe import CASH_TICKER, Equity, Universe

TOTAL_BP = 10000
RULES_VERSION = "v1, author judgment"

Action = Literal["buy", "hold", "reduce", "sell"]
Cap = Literal[
    "max_single_stock_pct",
    "max_sector_pct",
    "equity_ceiling",
    "universe",
    "listing_dates",
]


class SolverError(ValueError):
    """The inputs are invalid, or no output satisfies the hard caps."""


@dataclass(frozen=True)
class Holding:
    ticker: str
    quantity: int
    price_paisa: int
    must_keep: bool = False


@dataclass(frozen=True)
class ConstraintConflict:
    ticker: str
    current_value_paisa: int
    allowed_value_paisa: int
    cap: Cap
    explanation: str


@dataclass(frozen=True)
class RebalanceResult:
    total_paisa: int
    weights_bp: dict[str, int]  # stocks with shares, then CASH; sums to 10000
    amounts_paisa: dict[str, int]  # same keys; sums to total_paisa
    current_quantities: dict[str, int]  # every held or bought ticker
    final_quantities: dict[str, int]  # same keys
    actions: dict[str, Action]  # same keys
    conflicts: tuple[ConstraintConflict, ...]
    notes: tuple[str, ...]
    solver_used: bool  # any cap cut, must_keep raise or sale for the universe
    universe_version: str | None


def rebalance(
    constraints: RiskConstraints,
    target_weights_bp: Mapping[str, int],
    holdings: Sequence[Holding],
    investable_capital_paisa: int,
    universe: Universe,
    as_of: date,
    prices_paisa: Mapping[str, int],
) -> RebalanceResult:
    """Rebalance ``holdings`` plus new capital toward ``target_weights_bp``.

    ``target_weights_bp`` is ``AllocationResult.weights_bp`` (CASH included,
    sums to 10000). ``prices_paisa`` gives prices for tickers not held; a
    held ticker's price is its ``Holding.price_paisa``.
    """
    by_ticker = {equity.ticker: equity for equity in universe.equities}
    _validate(target_weights_bp, holdings, investable_capital_paisa, prices_paisa, by_ticker)

    eligible = {equity.ticker for equity in universe.eligible_at(as_of)}
    held = {holding.ticker: holding for holding in holdings}
    notes: list[str] = []
    conflicts: list[ConstraintConflict] = []
    used = False

    # 1. Total value.
    total = investable_capital_paisa + sum(h.quantity * h.price_paisa for h in holdings)
    if total <= 0:
        raise SolverError("total portfolio value is zero: no holdings and no capital")

    # 2 and 5. Targets for tradeable, priced universe stocks, in universe order.
    targets: dict[str, int] = {}
    price: dict[str, int] = {}
    for equity in universe.equities:
        ticker = equity.ticker
        bp = target_weights_bp.get(ticker, 0)
        holding = held.get(ticker)
        if ticker not in eligible:
            if bp > 0 and holding is None:
                notes.append(
                    f"{ticker} is not tradeable on {as_of} (listed_from/listed_to): "
                    f"not bought, its target of {_bp(bp)} stays in CASH."
                )
            continue
        ticker_price = holding.price_paisa if holding is not None else prices_paisa.get(ticker)
        if ticker_price is None:
            if bp > 0:
                notes.append(
                    f"{ticker} has no price on {as_of}: not bought, its target of "
                    f"{_pkr(bp * total // TOTAL_BP)} stays in CASH."
                )
            continue
        price[ticker] = ticker_price
        targets[ticker] = bp * total // TOTAL_BP

    current_value = {t: held[t].quantity * price[t] for t in targets if t in held}
    keep = {t for t in targets if t in held and held[t].must_keep}

    # 3. must_keep holdings are not reduced below their current value by the target.
    for ticker in targets:
        if ticker in keep and current_value[ticker] > targets[ticker]:
            notes.append(
                f"{ticker} is must_keep: its target was raised from "
                f"{_pkr(targets[ticker])} to its current value {_pkr(current_value[ticker])}."
            )
            targets[ticker] = current_value[ticker]
            used = True

    # 4. Held tickers outside the universe, or not tradeable at as_of: sell in full.
    removed = [t for t in held if t not in by_ticker] + [
        t for t in held if t in by_ticker and t not in eligible
    ]
    for ticker in _ordered(removed, by_ticker):
        holding = held[ticker]
        value = holding.quantity * holding.price_paisa
        outside = ticker not in by_ticker
        reason = (
            "it is not in the universe file, so it is not allowed in the portfolio"
            if outside
            else f"it is not tradeable on {as_of} under the universe file's listing dates"
        )
        notes.append(f"{ticker} is sold in full ({_pkr(value)}): {reason}.")
        used = True
        if holding.must_keep:
            conflicts.append(
                ConstraintConflict(
                    ticker=ticker,
                    current_value_paisa=value,
                    allowed_value_paisa=0,
                    cap="universe" if outside else "listing_dates",
                    explanation=(
                        f"{ticker} is marked must_keep, but {reason}; "
                        f"its whole holding of {_pkr(value)} is sold."
                    ),
                )
            )

    # 6. Hard caps.
    single_bp = _floor_bp(constraints.max_single_stock_pct)
    sector_bp = _floor_bp(constraints.max_sector_pct)
    equity_bp = min(
        _floor_bp(constraints.max_equity_pct),
        TOTAL_BP - _ceil_bp(constraints.min_liquidity_pct),
    )
    single_cap = single_bp * total // TOTAL_BP
    sector_cap = sector_bp * total // TOTAL_BP
    equity_cap = equity_bp * total // TOTAL_BP

    for ticker in targets:
        if targets[ticker] > single_cap:
            before = targets[ticker]
            targets[ticker] = single_cap
            used = True
            notes.append(
                f"{ticker} was cut from {_pkr(before)} to {_pkr(single_cap)} "
                f"to stay within max_single_stock_pct ({_bp(single_bp)})."
            )
            if ticker in keep and single_cap < current_value[ticker]:
                conflicts.append(
                    _conflict(ticker, current_value[ticker], single_cap, "max_single_stock_pct",
                              f"the single-stock limit of {_bp(single_bp)}")
                )

    for sector in universe.sectors():
        members = [t for t in targets if by_ticker[t].sector == sector]
        excess = sum(targets[t] for t in members) - sector_cap
        if excess > 0:
            used = True
            _cut(targets, members, excess, keep, current_value, "max_sector_pct",
                 f"the {sector} sector limit of {_bp(sector_bp)}", notes, conflicts)

    members = list(targets)
    excess = sum(targets.values()) - equity_cap
    if excess > 0:
        used = True
        _cut(targets, members, excess, keep, current_value, "equity_ceiling",
             f"the total equity limit of {_bp(equity_bp)} "
             f"(min of max_equity_pct and 100 - min_liquidity_pct)", notes, conflicts)

    # 7. Share quantities and actions.
    current_qty: dict[str, int] = {}
    final_qty: dict[str, int] = {}
    for ticker, target in targets.items():
        lot = by_ticker[ticker].board_lot
        p = price[ticker]
        holding = held.get(ticker)
        if holding is None:
            quantity = buy_quantity(target, p, lot)
            if quantity == 0:
                if target > 0:
                    notes.append(
                        f"{ticker}: its target of {_pkr(target)} buys less than "
                        f"{'one board lot' if lot else 'one share'} at {_pkr(p)}; "
                        f"the money stays in CASH."
                    )
                continue
            current_qty[ticker], final_qty[ticker] = 0, quantity
            continue
        held_qty = holding.quantity
        if target >= current_value[ticker]:
            quantity = held_qty + buy_quantity(target - current_value[ticker], p, lot)
        else:
            to_sell = held_qty - target // p
            if lot is not None:
                to_sell = -(-to_sell // lot) * lot  # round up to whole lots
            quantity = held_qty - sell_quantity(held_qty, to_sell, lot)
        if quantity * p > target:
            raise SolverError(f"{ticker}: value {quantity * p} above target {target}")
        current_qty[ticker], final_qty[ticker] = held_qty, quantity
    for ticker in _ordered(removed, by_ticker):
        current_qty[ticker], final_qty[ticker] = held[ticker].quantity, 0

    actions: dict[str, Action] = {
        ticker: _action(current_qty[ticker], final_qty[ticker]) for ticker in current_qty
    }

    # 8. Weights and amounts from the real values.
    weights: dict[str, int] = {}
    amounts: dict[str, int] = {}
    for ticker, quantity in final_qty.items():
        if quantity > 0:
            value = quantity * price[ticker]
            amounts[ticker] = value
            weights[ticker] = value * TOTAL_BP // total
    amounts[CASH_TICKER] = total - sum(amounts.values())
    weights[CASH_TICKER] = TOTAL_BP - sum(weights.values())

    # 9. Re-check before returning.
    _check(weights, amounts, total, constraints, by_ticker, eligible)

    lot_equities: Iterable[Equity] = [by_ticker[t] for t in targets]
    notes.extend(lot_notes(lot_equities))

    return RebalanceResult(
        total_paisa=total,
        weights_bp=weights,
        amounts_paisa=amounts,
        current_quantities=current_qty,
        final_quantities=final_qty,
        actions=actions,
        conflicts=tuple(conflicts),
        notes=tuple(notes),
        solver_used=used,
        universe_version=universe.version,
    )


def _cut(
    targets: dict[str, int],
    members: list[str],
    excess: int,
    keep: set[str],
    current_value: Mapping[str, int],
    cap: Cap,
    label: str,
    notes: list[str],
    conflicts: list[ConstraintConflict],
) -> None:
    """Take at least ``excess`` paisa from ``members``, in three tiers."""
    before = {t: targets[t] for t in members}
    tiers = (
        lambda: {t: targets[t] for t in members if t not in keep},
        lambda: {t: max(0, targets[t] - current_value[t]) for t in members if t in keep},
        lambda: {t: targets[t] for t in members if t in keep},
    )
    for tier in tiers:
        if excess <= 0:
            break
        excess -= _take(targets, tier(), excess)
    if excess > 0:
        raise SolverError(f"cannot satisfy {label}")
    for ticker in members:
        if targets[ticker] < before[ticker]:
            notes.append(
                f"{ticker} was cut from {_pkr(before[ticker])} to "
                f"{_pkr(targets[ticker])} to stay within {label}."
            )
            if ticker in keep and targets[ticker] < current_value[ticker]:
                conflicts.append(
                    _conflict(ticker, current_value[ticker], targets[ticker], cap, label)
                )


def _take(targets: dict[str, int], reducible: Mapping[str, int], excess: int) -> int:
    """Cut each ticker by ceil(its share of min(excess, capacity)); return the total cut."""
    capacity = sum(reducible.values())
    if capacity <= 0:
        return 0
    wanted = min(excess, capacity)
    taken = 0
    for ticker, room in reducible.items():
        cut = min(room, -(-room * wanted // capacity))
        targets[ticker] -= cut
        taken += cut
    return taken


def _conflict(ticker: str, current: int, allowed: int, cap: Cap, label: str) -> ConstraintConflict:
    return ConstraintConflict(
        ticker=ticker,
        current_value_paisa=current,
        allowed_value_paisa=allowed,
        cap=cap,
        explanation=(
            f"{ticker} is marked must_keep, but its current value {_pkr(current)} "
            f"is above {label}; it can be kept only up to {_pkr(allowed)}, "
            f"and the rest is sold."
        ),
    )


def _action(current: int, final: int) -> Action:
    if final > current:
        return "buy"
    if final == current:
        return "hold"
    return "sell" if final == 0 else "reduce"


def _check(
    weights: Mapping[str, int],
    amounts: Mapping[str, int],
    total: int,
    constraints: RiskConstraints,
    by_ticker: Mapping[str, Equity],
    eligible: set[str],
) -> None:
    if sum(weights.values()) != TOTAL_BP:
        raise SolverError("weights do not sum to 10000")
    if sum(amounts.values()) != total:
        raise SolverError("amounts do not sum to the total")
    if any(v < 0 for v in weights.values()) or any(v < 0 for v in amounts.values()):
        raise SolverError("negative weight or amount")
    hundred = Decimal(100)
    sector_weight: dict[str, int] = {}
    for ticker, bp in weights.items():
        if ticker == CASH_TICKER:
            continue
        if ticker not in by_ticker or ticker not in eligible:
            raise SolverError(f"{ticker} is not an eligible universe stock")
        if Decimal(bp) / hundred > constraints.max_single_stock_pct:
            raise SolverError(f"{ticker} above max_single_stock_pct")
        sector = by_ticker[ticker].sector
        sector_weight[sector] = sector_weight.get(sector, 0) + bp
    for sector, bp in sector_weight.items():
        if Decimal(bp) / hundred > constraints.max_sector_pct:
            raise SolverError(f"{sector} above max_sector_pct")
    if Decimal(TOTAL_BP - weights[CASH_TICKER]) / hundred > constraints.max_equity_pct:
        raise SolverError("equity above max_equity_pct")
    if Decimal(weights[CASH_TICKER]) / hundred < constraints.min_liquidity_pct:
        raise SolverError("CASH below min_liquidity_pct")


def _validate(
    target_weights_bp: Mapping[str, int],
    holdings: Sequence[Holding],
    capital: int,
    prices_paisa: Mapping[str, int],
    by_ticker: Mapping[str, Equity],
) -> None:
    for ticker, bp in target_weights_bp.items():
        if ticker != CASH_TICKER and ticker not in by_ticker:
            raise SolverError(f"target ticker {ticker} is not in the universe")
        _int(f"target weight for {ticker}", bp, 0)
    if sum(target_weights_bp.values()) != TOTAL_BP:
        raise SolverError("target weights must sum to 10000")
    _int("investable_capital_paisa", capital, 0)
    seen: set[str] = set()
    for holding in holdings:
        if not isinstance(holding, Holding):
            raise SolverError("holdings must be Holding instances")
        if not isinstance(holding.ticker, str) or not holding.ticker.strip():
            raise SolverError("holding ticker must be a non-empty string")
        if holding.ticker == CASH_TICKER:
            raise SolverError("CASH is not a stock holding")
        if holding.ticker in seen:
            raise SolverError(f"duplicate holding {holding.ticker}")
        seen.add(holding.ticker)
        _int(f"{holding.ticker} quantity", holding.quantity, 1)
        _int(f"{holding.ticker} price_paisa", holding.price_paisa, 1)
        if not isinstance(holding.must_keep, bool):
            raise SolverError(f"{holding.ticker} must_keep must be a bool")
    held_price = {h.ticker: h.price_paisa for h in holdings}
    for ticker, p in prices_paisa.items():
        if ticker not in by_ticker:
            raise SolverError(f"price given for {ticker}, which is not in the universe")
        _int(f"{ticker} price", p, 1)
        if ticker in held_price and held_price[ticker] != p:
            raise SolverError(f"{ticker}: price in prices_paisa differs from the holding's price")


def _int(name: str, value: object, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SolverError(f"{name} must be an int")
    if value < minimum:
        raise SolverError(f"{name} must be >= {minimum}")


def _ordered(tickers: Iterable[str], by_ticker: Mapping[str, Equity]) -> list[str]:
    """Universe tickers in universe order, then the rest sorted."""
    order = {t: i for i, t in enumerate(by_ticker)}
    inside = sorted((t for t in tickers if t in order), key=order.__getitem__)
    return inside + sorted(t for t in tickers if t not in order)


def _floor_bp(pct: Decimal) -> int:
    return int((pct * 100).to_integral_value(rounding=ROUND_FLOOR))


def _ceil_bp(pct: Decimal) -> int:
    return int((pct * 100).to_integral_value(rounding=ROUND_CEILING))


def _pkr(paisa: int) -> str:
    return f"PKR {paisa // 100:,}.{paisa % 100:02d}"


def _bp(bp: int) -> str:
    return f"{bp // 100}.{bp % 100:02d}%"
