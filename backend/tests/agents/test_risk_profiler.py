"""Tests for app/agents/risk_profiler.py. Synthetic answers only (Rule 9)."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest

from app.agents import risk_profiler as rp
from app.schemas.risk_profiler import InvestorQuestionnaire, RiskProfilerInput

# Every option, most conservative first.
OPTIONS: dict[str, list[Any]] = {
    "risk_tolerance": ["low", "medium", "high"],
    "time_horizon": ["short", "medium", "long"],
    "investment_goal": [
        "capital_preservation",
        "income",
        "balanced_growth",
        "capital_growth",
    ],
    "investment_experience": ["beginner", "intermediate", "experienced"],
    "maximum_acceptable_loss_pct": [
        Decimal("0"),
        Decimal("9.99"),
        Decimal("10"),
        Decimal("24.99"),
        Decimal("25"),
        Decimal("100"),
    ],
    "liquidity_need": ["high", "medium", "low"],
    "reaction_to_20pct_loss": ["sell_all", "sell_some", "hold", "buy_more"],
}
BASE: dict[str, Any] = {
    "portfolio_mode": "new",
    "investable_capital_pkr": Decimal("987654"),
}


def _input(**answers: Any) -> RiskProfilerInput:
    return RiskProfilerInput(questionnaire=InvestorQuestionnaire(**BASE, **answers))


def _all_answers() -> Iterator[dict[str, Any]]:
    keys = list(OPTIONS)
    for combo in itertools.product(*(OPTIONS[k] for k in keys)):
        yield dict(zip(keys, combo, strict=True))


MIDDLE = {
    **{k: v[1] for k, v in OPTIONS.items()},
    "maximum_acceptable_loss_pct": Decimal("15"),
}


def test_every_answer_combination_gives_valid_constraints() -> None:
    n = 0
    for answers in _all_answers():
        out = rp.run(_input(**answers))  # RiskConstraints validates itself
        c = out.constraints
        assert c.max_equity_pct + c.min_liquidity_pct == Decimal("100")
        assert c.max_single_stock_pct <= c.max_sector_pct <= c.max_equity_pct
        assert set(c.behavioral_flags) <= set(rp.BEHAVIORAL_FLAGS)
        assert c.time_horizon == answers["time_horizon"]
        n += 1
    assert n == 3 * 3 * 4 * 3 * 6 * 3 * 4


def test_same_answers_same_output() -> None:
    a = rp.run(_input(**MIDDLE)).model_dump()
    b = rp.run(_input(**MIDDLE)).model_dump()
    assert a == b


def test_more_conservative_answer_never_allows_more_risk() -> None:
    """RQ3 monotonicity: one answer moved one step safer, all else equal,
    never raises the level or the equity limit, never lowers cash."""
    order = rp.LEVELS.index
    for answers in _all_answers():
        base = rp.run(_input(**answers)).constraints
        for key, opts in OPTIONS.items():
            i = opts.index(answers[key])
            if i == 0:
                continue
            safer = rp.run(_input(**{**answers, key: opts[i - 1]})).constraints
            assert order(safer.risk_level) <= order(base.risk_level), (key, answers)
            assert safer.max_equity_pct <= base.max_equity_pct
            assert safer.min_liquidity_pct >= base.min_liquidity_pct


def test_levels_cover_the_whole_range() -> None:
    safest = {k: v[0] for k, v in OPTIONS.items()}
    boldest = {k: v[-1] for k, v in OPTIONS.items()}
    assert rp.run(_input(**safest)).constraints.risk_level == "conservative"
    assert rp.run(_input(**MIDDLE)).constraints.risk_level == "moderate"
    out = rp.run(_input(**boldest))
    assert out.constraints.risk_level == "aggressive"
    assert out.constraints.max_equity_pct == Decimal("85")
    assert out.constraints.behavioral_flags == []


def test_lower_of_willingness_and_capacity_wins() -> None:
    eager_but_short = {
        **{k: v[-1] for k, v in OPTIONS.items()},
        "time_horizon": "short",
        "liquidity_need": "high",
        "maximum_acceptable_loss_pct": Decimal("5"),
    }
    a = rp.assess(InvestorQuestionnaire(**BASE, **eager_but_short))
    assert (a.willingness_level, a.capacity_level) == ("aggressive", "conservative")
    out = rp.run(_input(**eager_but_short))
    assert out.constraints.risk_level == "conservative"
    assert "appetite_exceeds_capacity" in out.constraints.behavioral_flags
    assert "inconsistent_loss_answers" in out.constraints.behavioral_flags
    assert "short_horizon_growth_goal" in out.constraints.behavioral_flags
    assert len(out.warnings) == 2


def test_beginner_is_held_at_moderate() -> None:
    bold_beginner = {
        **{k: v[-1] for k, v in OPTIONS.items()},
        "investment_experience": "beginner",
    }
    out = rp.run(_input(**bold_beginner))
    assert out.constraints.risk_level == "moderate"
    assert out.constraints.behavioral_flags == [
        "inexperienced_investor",
        "experience_cap_applied",
    ]
    assert "held at moderate" in out.rationale


def test_panic_seller_flagged() -> None:
    out = rp.run(_input(**{**MIDDLE, "reaction_to_20pct_loss": "sell_all"}))
    assert "panic_selling_risk" in out.constraints.behavioral_flags


def test_rationale_states_only_computed_numbers() -> None:
    out = rp.run(_input(**MIDDLE))
    c = out.constraints
    assert out.rationale.startswith("Risk level: moderate.")
    assert f"at most {c.max_equity_pct}% in shares" in out.rationale
    assert f"at least {c.min_liquidity_pct}% in cash" in out.rationale


@pytest.mark.parametrize("mode", ["new", "rebalance"])
def test_capital_and_holdings_never_leave_the_profiler(mode: str) -> None:
    """Rule 1: the constraints and rationale carry no capital or holdings."""
    q = InvestorQuestionnaire(
        **MIDDLE,
        portfolio_mode=mode,
        investable_capital_pkr=Decimal("987654"),
        existing_holdings=[
            {"ticker": "LUCK", "quantity": Decimal("4321"), "must_keep": True}
        ],
    )
    out = rp.run(RiskProfilerInput(questionnaire=q))
    text = out.model_dump_json()
    for secret in ("987654", "4321", "LUCK", "must_keep", "rebalance"):
        assert secret not in text
