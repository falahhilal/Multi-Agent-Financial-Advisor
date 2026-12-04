"""Turn an ``AllocationResult`` into a ``PortfolioConstructorOutput`` (Rule 3).

Mode "new" only. Pure ``int`` and ``Decimal`` arithmetic; no float, no model,
no network, no clock (``now`` is passed in). Every number in the output comes
from the ``AllocationResult`` or the build context; every sentence is built
here from those numbers.

Money is worked in integer paisa (1 PKR = 100 paisa):
- each stock gets floor(weight_bp x total_paisa / 10000);
- CASH gets total_paisa minus the stock amounts,
so the amounts sum to the portfolio value exactly.

Checks the schema already makes (weights sum to 100, caps, CASH present once,
citation ids known, aware timestamp) are left to the schema: the model is
constructed and allowed to raise.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Context, Decimal, localcontext
from typing import Literal

from ..schemas.debate import DebateOutput, UnresolvedProposition
from ..schemas.portfolio import (
    AllocationLine,
    AuditTrailEntry,
    PortfolioBuildContext,
    PortfolioConstructorOutput,
)
from ..schemas.risk_profiler import RiskConstraints
from .allocation import TOTAL_BP, AllocationResult, TieBreak
from .universe import CASH_TICKER, Universe

PAISA_PER_PKR = 100
METRICS_WARNING = "prices unadjusted; metrics not attached"
# Large enough that capital * 100 is exact for any realistic PKR amount.
_PRECISION = 60

WinningAgent = Literal["macro", "sector", "consensus", "mixed"]


class PortfolioOutputError(ValueError):
    """The inputs cannot be turned into a portfolio output."""


def build_new_portfolio_output(
    result: AllocationResult,
    constraints: RiskConstraints,
    debate: DebateOutput,
    context: PortfolioBuildContext,
    universe: Universe,
    now: datetime,
) -> PortfolioConstructorOutput:
    """Build the final new-portfolio output. Same input, same output."""
    if context.portfolio_mode != "new":
        raise PortfolioOutputError(
            f"build_new_portfolio_output handles portfolio_mode 'new' only, "
            f"got {context.portfolio_mode!r}"
        )
    if debate.as_of_date != context.as_of_date:
        raise PortfolioOutputError(
            f"debate date {debate.as_of_date} does not match portfolio date {context.as_of_date}"
        )
    if result.universe_version != universe.version:
        raise PortfolioOutputError(
            f"allocation used universe {result.universe_version!r}, "
            f"but universe {universe.version!r} was passed"
        )

    sector_of = {e.ticker: e.sector for e in universe.equities}
    unknown = sorted(t for t in result.weights_bp if t != CASH_TICKER and t not in sector_of)
    if unknown:
        raise PortfolioOutputError(f"tickers not in universe {universe.version!r}: {unknown}")
    if CASH_TICKER not in result.weights_bp:
        raise PortfolioOutputError("allocation has no CASH weight")

    steps = _classify_notes(result, universe)
    capped_sectors = _capped_sectors(steps, universe)
    tie_by_topic = {tb.topic: tb for tb in result.tie_breaks}

    total_paisa = _to_paisa(context.investable_capital_pkr)
    sector_bp: dict[str, int] = {}
    for ticker, bp in result.weights_bp.items():
        if ticker != CASH_TICKER:
            sector_bp[sector_of[ticker]] = sector_bp.get(sector_of[ticker], 0) + bp

    # Stocks in universe file order, then CASH last.
    lines: list[AllocationLine] = []
    stock_paisa = 0
    for equity in universe.equities:
        bp = result.weights_bp.get(equity.ticker)
        if bp is None or bp == 0:
            continue
        paisa = bp * total_paisa // TOTAL_BP
        stock_paisa += paisa
        lines.append(
            AllocationLine(
                ticker=equity.ticker,
                sector=equity.sector,
                weight_pct=_bp_to_pct(bp),
                amount_pkr=_paisa_to_pkr(paisa),
                rationale=_stock_rationale(
                    equity.ticker,
                    equity.sector,
                    bp,
                    sector_bp[equity.sector],
                    equity.sector in capped_sectors,
                    tie_by_topic.get(equity.sector),
                ),
            )
        )
    cash_bp = result.weights_bp[CASH_TICKER]
    lines.append(
        AllocationLine(
            ticker=CASH_TICKER,
            sector=None,
            weight_pct=_bp_to_pct(cash_bp),
            amount_pkr=_paisa_to_pkr(total_paisa - stock_paisa),
            rationale=_cash_rationale(
                cash_bp,
                any(step == "spill" and "moved to CASH" in note for step, note in steps),
                tie_by_topic.get("overall"),
            ),
        )
    )

    triggered = bool(result.tie_breaks)
    return PortfolioConstructorOutput(
        status="success",
        as_of_date=context.as_of_date,
        portfolio_mode="new",
        total_portfolio_value_pkr=context.investable_capital_pkr,
        allocations=lines,
        constraints_applied=constraints,
        metrics=None,
        debate_summary=debate.debate_summary,
        winning_agent=_winning_agent(result.tie_breaks),
        tie_breaker_triggered=triggered,
        tie_breaker_reason=(
            " ".join(tb.explanation for tb in result.tie_breaks) if triggered else None
        ),
        unresolved_sectors_resolved=[tb.topic for tb in result.tie_breaks],
        confidence_score=debate.confidence_score,
        source_citations=list(debate.source_citations),
        audit_trail=_audit_trail(result, steps, debate, now),
        warnings=[METRICS_WARNING],
    )


# ------------------------------------------------------------------ notes


def _classify_notes(result: AllocationResult, universe: Universe) -> list[tuple[str, str]]:
    """Name the step behind each audit note, from its position and wording.

    ``allocation.py`` writes, in order: one note per tie-break, the budget
    note, an optional all-zero-tilt note, one note per spill event, an
    optional within-sector-split note and single-stock-cap notes, the CASH
    note, and an optional universe note. A note that fits none of these is
    refused, so a new note kind cannot slip into the trail unnamed.
    """
    notes = result.audit_notes
    n_ties = len(result.tie_breaks)
    if len(notes) <= n_ties:
        raise PortfolioOutputError("audit notes are missing the budget note")
    steps: list[tuple[str, str]] = []
    for i, note in enumerate(notes):
        if i < n_ties:
            if note != result.tie_breaks[i].explanation:
                raise PortfolioOutputError(f"audit note {i + 1} is not tie-break {i + 1}'s explanation")
            steps.append(("tie_break", note))
        elif i == n_ties:
            steps.append(("budget", note))
        else:
            steps.append((_later_step(note, universe), note))
    spills = sum(1 for step, _ in steps if step == "spill")
    if spills != result.spill_events:
        raise PortfolioOutputError(
            f"{spills} spill notes but spill_events is {result.spill_events}"
        )
    return steps


def _later_step(note: str, universe: Universe) -> str:
    if note.startswith("CASH is "):
        return "cash_remainder"
    if note.startswith("Some stocks have no board_lot"):
        return "universe_note"
    if note.startswith("Every sector tilted to zero"):
        return "sector_tilt"
    if note.startswith("Inside each sector"):
        return "within_sector_split"
    if note.startswith("In ") and "single-stock cap" in note:
        return "stock_cap"
    if _spill_sector(note, universe) is not None:
        return "spill"
    raise PortfolioOutputError(f"unrecognised audit note: {note!r}")


def _spill_sector(note: str, universe: Universe) -> str | None:
    for sector in universe.sectors():
        if note.startswith((f"{sector} was above its cap", f"{sector} has no eligible stock")):
            return sector
    return None


def _capped_sectors(steps: list[tuple[str, str]], universe: Universe) -> set[str]:
    """Sectors held at their cap by a spill event (not those with no stock)."""
    return {
        sector
        for step, note in steps
        if step == "spill"
        and (sector := _spill_sector(note, universe)) is not None
        and note.startswith(f"{sector} was above its cap")
    }


# -------------------------------------------------------------- audit trail


def _audit_trail(
    result: AllocationResult,
    steps: list[tuple[str, str]],
    debate: DebateOutput,
    now: datetime,
) -> list[AuditTrailEntry]:
    unresolved: dict[str, UnresolvedProposition] = {
        item.topic: item for item in debate.unresolved
    }
    entries: list[AuditTrailEntry] = []
    tie_index = 0
    for step, note in steps:
        citations: list[str] = []
        if step == "tie_break":
            tb = result.tie_breaks[tie_index]
            tie_index += 1
            item = unresolved.get(tb.topic)
            if item is None:
                raise PortfolioOutputError(
                    f"tie-break on {tb.topic!r} has no matching unresolved proposition in the debate"
                )
            side = item.macro if tb.chosen_side == "macro" else item.sector
            citations = list(side.source_citation_ids)
        entries.append(
            AuditTrailEntry(
                sequence=len(entries) + 1,
                timestamp=now,
                actor="quant",
                step=step,
                explanation=note,
                source_citation_ids=citations,
            )
        )
    universe_text = (
        f"universe {result.universe_version}"
        if result.universe_version is not None
        else "an unversioned universe file"
    )
    entries.append(
        AuditTrailEntry(
            sequence=len(entries) + 1,
            timestamp=now,
            actor="quant",
            step="versions",
            explanation=(
                f"Weights were computed with quant parameters {result.params_version} "
                f"and {universe_text}."
            ),
        )
    )
    return entries


# --------------------------------------------------------------- rationale


def _stock_rationale(
    ticker: str,
    sector: str,
    bp: int,
    sector_total_bp: int,
    capped: bool,
    tie: TieBreak | None,
) -> str:
    parts = [
        (
            f"{ticker} is {_pct_text(bp)} of the portfolio, part of the "
            f"{_pct_text(sector_total_bp)} given to {sector}."
        )
    ]
    if capped:
        parts.append(
            f"{sector} was held at its sector cap; the money above the cap went elsewhere."
        )
    if tie is not None:
        parts.append(
            f"The tie-breaker settled {sector} with {tie.chosen_side.capitalize()}'s "
            f"'{tie.chosen_stance}' view."
        )
    return " ".join(parts)


def _cash_rationale(bp: int, spilled_to_cash: bool, overall_tie: TieBreak | None) -> str:
    parts = [
        (
            f"CASH is {_pct_text(bp)} of the portfolio: everything not placed in stocks, "
            "including amounts lost rounding each stock down."
        )
    ]
    if spilled_to_cash:
        parts.append("It includes money no sector could hold under its cap.")
    if overall_tie is not None:
        parts.append(
            f"The tie-breaker set the overall stock view to "
            f"{overall_tie.chosen_side.capitalize()}'s '{overall_tie.chosen_stance}'."
        )
    return " ".join(parts)


def _winning_agent(tie_breaks: tuple[TieBreak, ...]) -> WinningAgent:
    if not tie_breaks:
        return "consensus"
    sides = {tb.chosen_side for tb in tie_breaks}
    if len(sides) == 1:
        return tie_breaks[0].chosen_side
    return "mixed"


# ----------------------------------------------------------------- numbers


def _to_paisa(capital_pkr: Decimal) -> int:
    """Exact integer paisa; refuse capital with fractions of a paisa."""
    with localcontext(Context(prec=_PRECISION)):
        paisa = capital_pkr * PAISA_PER_PKR
        if paisa != paisa.to_integral_value():
            raise PortfolioOutputError(
                f"investable capital {capital_pkr} PKR has fractions of a paisa"
            )
        return int(paisa)


def _bp_to_pct(bp: int) -> Decimal:
    """Basis points of the portfolio -> percentage with two decimals."""
    return Decimal(bp).scaleb(-2)


def _paisa_to_pkr(paisa: int) -> Decimal:
    return Decimal(paisa).scaleb(-2)


def _pct_text(bp: int) -> str:
    return f"{_bp_to_pct(bp)}%"
