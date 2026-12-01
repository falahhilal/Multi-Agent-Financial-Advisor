"""Risk Profiler Agent: questionnaire answers -> hard risk constraints.

The only agent that reads the investor's answers (CLAUDE.md Rule 1). Every
number it returns comes from the rule table below, never from a model
(Rule 3), so the same answers always give the same constraints.

How the level is chosen (rules ``RULES_VERSION``):

1. **Willingness** to take risk: risk tolerance, reaction to a 20% loss and
   investment goal, 0-2 points each (0-6 in total).
2. **Capacity** to take risk: time horizon, liquidity need and maximum
   acceptable loss, 0-2 points each (0-6 in total).
3. Each total maps to a level: 0-2 conservative, 3-4 moderate, 5-6
   aggressive. The investor gets the **lower** of the two levels: someone
   willing but unable to bear losses is not put in an aggressive portfolio.
4. A beginner is capped at moderate.

The level then fixes the limits in ``LIMITS``. In a universe of shares plus
CASH, cash is whatever is not in shares, so ``min_liquidity_pct`` is set to
``100 - max_equity_pct``.

Not used here: ``portfolio_mode``, ``investable_capital_pkr`` and
``existing_holdings``. They go to deterministic quant
(``PortfolioBuildContext``) and never into the constraints or the rationale.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.schemas.risk_profiler import (
    InvestorQuestionnaire,
    RiskConstraints,
    RiskProfilerInput,
    RiskProfilerOutput,
)

RULES_VERSION = "risk-rules-v1"

RiskLevel = Literal["conservative", "moderate", "aggressive"]
LEVELS: tuple[RiskLevel, ...] = ("conservative", "moderate", "aggressive")

# Points per answer, from most to least conservative option.
RISK_TOLERANCE_POINTS = {"low": 0, "medium": 1, "high": 2}
REACTION_POINTS = {"sell_all": 0, "sell_some": 1, "hold": 2, "buy_more": 2}
GOAL_POINTS = {
    "capital_preservation": 0,
    "income": 1,
    "balanced_growth": 1,
    "capital_growth": 2,
}
HORIZON_POINTS = {"short": 0, "medium": 1, "long": 2}
LIQUIDITY_POINTS = {"high": 0, "medium": 1, "low": 2}
LOSS_MEDIUM_FROM = Decimal("10")  # maximum acceptable loss 10% to under 25%
LOSS_HIGH_FROM = Decimal("25")  # 25% or more


@dataclass(frozen=True)
class Limits:
    max_equity_pct: Decimal
    max_single_stock_pct: Decimal
    max_sector_pct: Decimal

    @property
    def min_liquidity_pct(self) -> Decimal:
        return Decimal("100") - self.max_equity_pct


LIMITS: dict[RiskLevel, Limits] = {
    "conservative": Limits(Decimal("30"), Decimal("5"), Decimal("15")),
    "moderate": Limits(Decimal("60"), Decimal("10"), Decimal("25")),
    "aggressive": Limits(Decimal("85"), Decimal("15"), Decimal("35")),
}

# Every flag this agent can raise, in the order it reports them.
BEHAVIORAL_FLAGS = (
    "panic_selling_risk",  # would sell everything after a 20% fall
    "inexperienced_investor",  # beginner
    "experience_cap_applied",  # beginner held at moderate
    "appetite_exceeds_capacity",  # willing to take more risk than they can bear
    "inconsistent_loss_answers",  # risk tolerance and loss limit disagree
    "short_horizon_growth_goal",  # wants growth over a short horizon
    "high_liquidity_need",  # may need the money back soon
)


def _level(points: int) -> RiskLevel:
    if points <= 2:
        return "conservative"
    if points <= 4:
        return "moderate"
    return "aggressive"


def _loss_points(loss_pct: Decimal) -> int:
    if loss_pct >= LOSS_HIGH_FROM:
        return 2
    if loss_pct >= LOSS_MEDIUM_FROM:
        return 1
    return 0


@dataclass(frozen=True)
class Assessment:
    """Intermediate scores, kept so the rationale and tests can show them."""

    willingness_points: int
    capacity_points: int
    willingness_level: RiskLevel
    capacity_level: RiskLevel
    risk_level: RiskLevel
    flags: tuple[str, ...]


def assess(q: InvestorQuestionnaire) -> Assessment:
    willingness = (
        RISK_TOLERANCE_POINTS[q.risk_tolerance]
        + REACTION_POINTS[q.reaction_to_20pct_loss]
        + GOAL_POINTS[q.investment_goal]
    )
    capacity = (
        HORIZON_POINTS[q.time_horizon]
        + LIQUIDITY_POINTS[q.liquidity_need]
        + _loss_points(q.maximum_acceptable_loss_pct)
    )
    w_level, c_level = _level(willingness), _level(capacity)
    level = min(w_level, c_level, key=LEVELS.index)
    capped = q.investment_experience == "beginner" and level == "aggressive"
    if capped:
        level = "moderate"

    raised = {
        "panic_selling_risk": q.reaction_to_20pct_loss == "sell_all",
        "inexperienced_investor": q.investment_experience == "beginner",
        "experience_cap_applied": capped,
        "appetite_exceeds_capacity": LEVELS.index(w_level) > LEVELS.index(c_level),
        "inconsistent_loss_answers": (
            q.risk_tolerance == "high"
            and q.maximum_acceptable_loss_pct < LOSS_MEDIUM_FROM
        )
        or (
            q.risk_tolerance == "low"
            and q.maximum_acceptable_loss_pct >= LOSS_HIGH_FROM
        ),
        "short_horizon_growth_goal": (
            q.time_horizon == "short" and q.investment_goal == "capital_growth"
        ),
        "high_liquidity_need": q.liquidity_need == "high",
    }
    flags = tuple(f for f in BEHAVIORAL_FLAGS if raised[f])
    return Assessment(willingness, capacity, w_level, c_level, level, flags)


def _words(value: str) -> str:
    return value.replace("_", " ")


def _pct(value: Decimal) -> str:
    return f"{value.normalize():f}%"


def _rationale(q: InvestorQuestionnaire, a: Assessment, lim: Limits) -> str:
    """Plain-English reasons. States only numbers this module computed."""
    lines = [
        f"Risk level: {a.risk_level}.",
        f"Willingness to take risk: {a.willingness_points} of 6 points "
        f"({a.willingness_level}), from risk tolerance "
        f"'{_words(q.risk_tolerance)}', reaction to a 20% loss "
        f"'{_words(q.reaction_to_20pct_loss)}' and goal "
        f"'{_words(q.investment_goal)}'.",
        f"Capacity to take risk: {a.capacity_points} of 6 points "
        f"({a.capacity_level}), from time horizon '{_words(q.time_horizon)}', "
        f"liquidity need '{_words(q.liquidity_need)}' and maximum acceptable "
        f"loss {_pct(q.maximum_acceptable_loss_pct)}.",
        "The lower of the two sets the level.",
    ]
    if "experience_cap_applied" in a.flags:
        lines.append("As a beginner, the level is held at moderate.")
    lines.append(
        f"Limits: at most {_pct(lim.max_equity_pct)} in shares, at least "
        f"{_pct(lim.min_liquidity_pct)} in cash, at most "
        f"{_pct(lim.max_single_stock_pct)} in one company and "
        f"{_pct(lim.max_sector_pct)} in one sector."
    )
    return " ".join(lines)


def _warnings(a: Assessment) -> list[str]:
    out = []
    if "inconsistent_loss_answers" in a.flags:
        out.append(
            "Risk tolerance and maximum acceptable loss disagree; "
            "confirm these answers with the investor."
        )
    if "appetite_exceeds_capacity" in a.flags:
        out.append(
            "The investor is willing to take more risk than their horizon, "
            "liquidity need or loss limit allows; the lower level was used."
        )
    return out


def run(inp: RiskProfilerInput) -> RiskProfilerOutput:
    """Derive the risk constraints for one questionnaire."""
    q = inp.questionnaire
    a = assess(q)
    lim = LIMITS[a.risk_level]
    constraints = RiskConstraints(
        risk_level=a.risk_level,
        max_equity_pct=lim.max_equity_pct,
        min_liquidity_pct=lim.min_liquidity_pct,
        max_single_stock_pct=lim.max_single_stock_pct,
        max_sector_pct=lim.max_sector_pct,
        time_horizon=q.time_horizon,
        behavioral_flags=list(a.flags),
    )
    return RiskProfilerOutput(
        status="success",
        constraints=constraints,
        rationale=_rationale(q, a, lim),
        warnings=_warnings(a),
    )
