"""Deterministic weights for a new portfolio (Rule 3). Mode "new" only.

Pure arithmetic on ``Decimal`` and ``int``; no float, no model, no network.
Rebalance mode, metrics and board-lot rounding are not here. Stock selection
lives in ``selection.py``; its result may be passed in as
``within_sector_weights``.

Steps:
1. Tie-break every unresolved proposition toward the lower stock exposure,
   using that side's own stance and confidence (never the placeholder in
   ``market_view``).
2. Stock ceiling = min(max_equity, 100 - min_liquidity); stock budget =
   ceiling x equity_use[overall stance].
3. Eligible stocks come from ``universe.eligible_at(as_of)``.
4. Sectors start equal, are tilted by 1 +/- sector_tilt x confidence and are
   rescaled so they sum to the budget exactly.
5. Sector capacity = min(max_sector, max_single_stock x eligible stocks).
   Excess spills to sectors with room in proportion to their size; when no
   sector has room it stays in CASH.
6. Equal split inside a sector (default). If ``within_sector_weights`` is
   given, split by those fractions instead; any stock above
   max_single_stock is cut to it and the excess goes to the sector's other
   stocks in proportion to their size, repeated until none is over. This
   always fits because step 5 keeps a sector at or below
   max_single_stock x eligible stocks.
7. Integer hundredths of a percent (basis points of the portfolio), every
   stock floored, remainder to CASH; total exactly 10000.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, Context, Decimal, localcontext
from typing import Literal

from ..schemas.debate import DebateOutput, UnresolvedProposition
from ..schemas.risk_profiler import RiskConstraints
from .params import AllocationParams
from .universe import CASH_TICKER, Equity, Universe

TOTAL_BP = 10000
# Lower rank = less stock exposure. The tie-breaker picks the lower rank.
SECTOR_EXPOSURE = {"underweight": 0, "neutral": 1, "overweight": 2}
OVERALL_EXPOSURE = {"reduce": 0, "hold": 1, "increase": 2}
# Working precision for intermediate Decimal arithmetic.
_PRECISION = 50
# Below this, a cap excess is arithmetic residue, not an event for the audit notes.
_RESIDUE = Decimal("1e-40")

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)


class AllocationError(ValueError):
    """The inputs cannot produce a valid allocation."""


@dataclass(frozen=True)
class TieBreak:
    topic: str
    macro_stance: str
    sector_stance: str
    chosen_side: Literal["macro", "sector"]
    chosen_stance: str
    confidence_score: Decimal
    explanation: str


@dataclass(frozen=True)
class AllocationResult:
    weights_bp: dict[str, int]  # ticker -> hundredths of a percent; includes CASH; sums to 10000
    tie_breaks: tuple[TieBreak, ...]
    spill_events: int
    audit_notes: tuple[str, ...]
    params_version: str
    universe_version: str | None


def allocate_new_portfolio(
    constraints: RiskConstraints,
    debate: DebateOutput,
    universe: Universe,
    as_of: date,
    params: AllocationParams,
    within_sector_weights: Mapping[str, Mapping[str, Decimal]] | None = None,
) -> AllocationResult:
    """Weights for a new portfolio. Same input, same output.

    ``within_sector_weights`` maps sector -> ticker -> fraction of that
    sector's money. When given, it must cover every sector that has an
    eligible stock at ``as_of``, list exactly those eligible tickers, and each
    sector's fractions must be non-negative and sum to exactly 1. Entries for
    sectors with no eligible stock are ignored. ``None`` keeps the equal split.
    """
    with localcontext(Context(prec=_PRECISION)):
        return _allocate(constraints, debate, universe, as_of, params, within_sector_weights)


def tie_break(item: UnresolvedProposition) -> TieBreak:
    """Pick the side whose stance carries less stock exposure."""
    ranks = OVERALL_EXPOSURE if item.topic == "overall" else SECTOR_EXPOSURE
    macro_rank, sector_rank = ranks[item.macro.stance], ranks[item.sector.stance]
    if macro_rank == sector_rank:
        raise AllocationError(
            f"{item.topic}: both sides have the same exposure "
            f"({item.macro.stance} / {item.sector.stance}); nothing to break"
        )
    side: Literal["macro", "sector"] = "macro" if macro_rank < sector_rank else "sector"
    chosen = item.macro if side == "macro" else item.sector
    topic = "the overall market" if item.topic == "overall" else item.topic
    explanation = (
        f"Macro and Sector still disagreed on {topic} after three rounds "
        f"(Macro: {item.macro.stance}, Sector: {item.sector.stance}). "
        f"The tie-breaker took {side.capitalize()}'s '{chosen.stance}' "
        f"because it puts less money in stocks."
    )
    return TieBreak(
        topic=item.topic,
        macro_stance=item.macro.stance,
        sector_stance=item.sector.stance,
        chosen_side=side,
        chosen_stance=chosen.stance,
        confidence_score=chosen.confidence_score,
        explanation=explanation,
    )


def _allocate(
    constraints: RiskConstraints,
    debate: DebateOutput,
    universe: Universe,
    as_of: date,
    params: AllocationParams,
    within_sector_weights: Mapping[str, Mapping[str, Decimal]] | None = None,
) -> AllocationResult:
    notes: list[str] = []
    sectors = universe.sectors()

    # 1. Tie-break first; unresolved topics never read market_view.
    tie_breaks = tuple(tie_break(item) for item in debate.unresolved)
    notes.extend(tb.explanation for tb in tie_breaks)
    decided: dict[str, tuple[str, Decimal]] = {
        tb.topic: (tb.chosen_stance, tb.confidence_score) for tb in tie_breaks
    }
    unknown = sorted(t for t in decided if t != "overall" and t not in sectors)
    if unknown:
        raise AllocationError(f"unresolved sectors not in the universe: {unknown}")
    for view in debate.market_view.sector_views:
        if view.sector not in decided:
            decided[view.sector] = (view.stance, view.confidence_score)
    missing = [s for s in sectors if s not in decided]
    if missing:
        raise AllocationError(f"no market view for universe sectors: {missing}")
    overall = (
        decided["overall"][0]
        if "overall" in decided
        else debate.market_view.overall_stock_view.view
    )

    # 2. Stock ceiling and budget.
    ceiling = min(constraints.max_equity_pct, HUNDRED - constraints.min_liquidity_pct)
    use = params.equity_use[overall]
    budget = ceiling * use
    notes.append(
        f"The stock ceiling is {_pct(ceiling)}: the lower of the "
        f"{_pct(constraints.max_equity_pct)} equity maximum and 100% minus the "
        f"{_pct(constraints.min_liquidity_pct)} liquidity minimum. The overall "
        f"view is '{overall}', so {_pct(use * HUNDRED)} of the ceiling, "
        f"{_pct(budget)}, goes to stocks."
    )

    # 3. Eligible stocks per sector, in universe file order.
    eligible = universe.eligible_at(as_of)
    by_sector = {s: tuple(e for e in eligible if e.sector == s) for s in sectors}
    if within_sector_weights is not None:
        _check_fractions(within_sector_weights, by_sector)

    # 4. Equal start, tilt, rescale to the budget exactly.
    start = budget / len(sectors)
    raw: dict[str, Decimal] = {}
    for s in sectors:
        stance, confidence = decided[s]
        if stance == "overweight":
            factor = ONE + params.sector_tilt * confidence
        elif stance == "underweight":
            factor = ONE - params.sector_tilt * confidence
        else:
            factor = ONE
        raw[s] = start * factor
    if budget > ZERO and sum(raw.values(), ZERO) == ZERO:
        notes.append("Every sector tilted to zero, so sectors were kept equal.")
    alloc = _scale_to(raw, budget, sectors)

    # 5. Sector caps; spill excess to sectors with room, else to CASH.
    capacity = {
        s: min(constraints.max_sector_pct, constraints.max_single_stock_pct * len(by_sector[s]))
        for s in sectors
    }
    spill_events = 0
    while True:
        over = [s for s in sectors if alloc[s] > capacity[s]]
        if not over:
            break
        excess_by = {s: alloc[s] - capacity[s] for s in over}
        for s in over:
            alloc[s] = capacity[s]
        room = [s for s in sectors if alloc[s] < capacity[s]]
        if room:
            shares = _scale_to({s: alloc[s] for s in room}, sum(excess_by.values(), ZERO), room)
            for s in room:
                alloc[s] += shares[s]
            destination = "the sectors that still had room, in proportion to their size"
        else:
            destination = "CASH, because every sector was full"
        for s in over:
            spill_events += 1
            reason = (
                f"has no eligible stock on {as_of.isoformat()}, so its cap is 0%"
                if not by_sector[s]
                else f"was above its cap of {_pct(capacity[s])}"
            )
            notes.append(f"{s} {reason}; {_pct(excess_by[s])} moved to {destination}.")

    # 6 and 7. Split inside each sector, floor to integer bp, CASH gets the rest.
    weights: dict[str, int] = {}
    if within_sector_weights is None:
        for s in sectors:
            stocks = by_sector[s]
            if not stocks:
                continue
            per_stock = alloc[s] / len(stocks)
            bp = int((per_stock * HUNDRED).to_integral_value(rounding=ROUND_FLOOR))
            for equity in stocks:
                weights[equity.ticker] = bp
    else:
        notes.append(
            "Inside each sector, money was split by the supplied within-sector "
            "weights instead of equally."
        )
        for s in sectors:
            stocks = by_sector[s]
            if not stocks:
                continue
            amounts = _split_sector(
                s,
                alloc[s],
                within_sector_weights[s],
                [e.ticker for e in stocks],
                constraints.max_single_stock_pct,
                notes,
            )
            for ticker, amount in amounts.items():
                weights[ticker] = int((amount * HUNDRED).to_integral_value(rounding=ROUND_FLOOR))
    cash_bp = TOTAL_BP - sum(weights.values())
    weights[CASH_TICKER] = cash_bp
    notes.append(
        f"CASH is {_pct(Decimal(cash_bp) / HUNDRED)}: everything not in stocks, "
        f"including what was lost rounding each stock down to 0.01%."
    )

    # 8. Null restrictions in the universe file.
    if any(
        e.board_lot is None or e.listed_from is None or e.listed_to is None for e in eligible
    ):
        notes.append(
            "Some stocks have no board_lot, listed_from or listed_to in the universe "
            "file: no restriction, lot rounding skipped."
        )

    _check(weights, constraints, universe)
    return AllocationResult(
        weights_bp=weights,
        tie_breaks=tie_breaks,
        spill_events=spill_events,
        audit_notes=tuple(notes),
        params_version=params.version,
        universe_version=universe.version,
    )


def _check_fractions(
    fractions: Mapping[str, Mapping[str, Decimal]],
    by_sector: Mapping[str, tuple[Equity, ...]],
) -> None:
    """Refuse within-sector weights that do not match the eligible stocks."""
    unknown = sorted(s for s in fractions if s not in by_sector)
    if unknown:
        raise AllocationError(f"within-sector weights for sectors not in the universe: {unknown}")
    for s, stocks in by_sector.items():
        if not stocks:
            continue
        if s not in fractions:
            raise AllocationError(f"no within-sector weights for {s}")
        given = fractions[s]
        expected = {e.ticker for e in stocks}
        if set(given) != expected:
            raise AllocationError(
                f"{s}: within-sector weights must list exactly the eligible stocks "
                f"{sorted(expected)}, got {sorted(given)}"
            )
        for ticker, value in given.items():
            if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
                raise AllocationError(f"{s}: weight for {ticker} must be a finite Decimal >= 0")
        if sum(given.values(), ZERO) != ONE:
            raise AllocationError(f"{s}: within-sector weights must sum to exactly 1")


def _split_sector(
    sector: str,
    amount: Decimal,
    fractions: Mapping[str, Decimal],
    tickers: list[str],
    cap: Decimal,
    notes: list[str],
) -> dict[str, Decimal]:
    """Split ``amount`` by ``fractions``, then enforce the single-stock ``cap``.

    A stock above the cap is cut to it; the excess goes to the sector's stocks
    still below the cap, in proportion to their size (equally if all of them
    are at 0). Each pass caps at least one more stock, so the loop ends.
    """
    shares = _scale_to({t: fractions[t] for t in tickers}, amount, tickers)
    capped: list[str] = []
    moved = ZERO
    while True:
        over = [t for t in tickers if shares[t] > cap]
        if not over:
            break
        excess = ZERO
        for t in over:
            excess += shares[t] - cap
            # Leftovers of 50-digit rounding are not worth naming in the audit.
            if shares[t] - cap > _RESIDUE and t not in capped:
                capped.append(t)
            shares[t] = cap
        room = [t for t in tickers if shares[t] < cap]
        if not room:
            if excess <= _RESIDUE:
                break  # rounding residue only; it ends up in CASH like any floor loss
            raise AllocationError(f"{sector}: stocks cannot hold the sector's amount under the cap")
        extra = _scale_to({t: shares[t] for t in room}, excess, room)
        for t in room:
            shares[t] += extra[t]
        moved += excess
    if capped:
        verb = "was" if len(capped) == 1 else "were"
        notes.append(
            f"In {sector}, {', '.join(capped)} {verb} above the {_pct(cap)} single-stock "
            f"cap; {_pct(moved)} moved to the sector's other stocks in proportion to their size."
        )
    return shares


def _scale_to(
    values: Mapping[str, Decimal], target: Decimal, order: tuple[str, ...] | list[str]
) -> dict[str, Decimal]:
    """Scale ``values`` to sum to ``target`` exactly; equal split if they sum to 0.

    Decimal division rounds at the 50th digit, so the leftover is added to the
    largest entry (first in ``order`` on ties) to make the sum exact.
    """
    total = sum((values[k] for k in order), ZERO)
    if total == ZERO:
        scaled = {k: target / len(order) for k in order}
    else:
        scaled = {k: target * values[k] / total for k in order}
    largest = max(order, key=lambda k: (scaled[k], -order.index(k)))
    scaled[largest] += target - sum((scaled[k] for k in order), ZERO)
    return scaled


def _check(weights: dict[str, int], constraints: RiskConstraints, universe: Universe) -> None:
    """Refuse to return weights that break a hard constraint."""
    if sum(weights.values()) != TOTAL_BP:
        raise AllocationError("weights do not sum to 10000")
    if any(bp < 0 for bp in weights.values()):
        raise AllocationError("negative weight")
    equity_bp = TOTAL_BP - weights[CASH_TICKER]
    if Decimal(equity_bp) > constraints.max_equity_pct * HUNDRED:
        raise AllocationError("equity above max_equity_pct")
    if Decimal(weights[CASH_TICKER]) < constraints.min_liquidity_pct * HUNDRED:
        raise AllocationError("CASH below min_liquidity_pct")
    sector_of = {e.ticker: e.sector for e in universe.equities}
    sector_bp: dict[str, int] = {}
    for ticker, bp in weights.items():
        if ticker == CASH_TICKER:
            continue
        if ticker not in sector_of:
            raise AllocationError(f"{ticker} is not in the universe")
        if Decimal(bp) > constraints.max_single_stock_pct * HUNDRED:
            raise AllocationError(f"{ticker} above max_single_stock_pct")
        sector_bp[sector_of[ticker]] = sector_bp.get(sector_of[ticker], 0) + bp
    for sector, bp in sector_bp.items():
        if Decimal(bp) > constraints.max_sector_pct * HUNDRED:
            raise AllocationError(f"{sector} above max_sector_pct")


def _pct(value: Decimal) -> str:
    """Plain percentage for audit notes, at most two decimals."""
    return f"{value.quantize(Decimal('0.01')).normalize():f}%"
