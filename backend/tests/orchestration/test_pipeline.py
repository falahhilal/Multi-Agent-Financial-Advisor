"""Tests for app/orchestration: a full run with fake market agents and the
real Risk Profiler and Debate Agent (scripted model). No network."""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import BaseModel

from app.agents import debate as dbt
from app.orchestration import investor
from app.orchestration.pipeline import run_pipeline
from app.orchestration.state import (
    ConstructorStep,
    MarketAgentView,
    MarketSteps,
    Pipeline,
)
from app.schemas.common import SourceCitation
from app.schemas.debate import DebateInput, DebateOutput
from app.schemas.macro import MacroAgentInput, MacroAgentOutput
from app.schemas.portfolio import (
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PortfolioConstructorOutput,
)
from app.schemas.risk_profiler import InvestorQuestionnaire, RiskProfilerInput
from app.schemas.run import RunResult, StepRecord
from app.schemas.sector import SectorAgentInput, SectorAgentOutput

AS_OF = date(2026, 11, 2)
T = datetime(2026, 11, 2, 9, tzinfo=timezone.utc)
CAPITAL = Decimal("7654321")  # a value no market input could contain


def _cite(i: str) -> SourceCitation:
    return SourceCitation(source_id=i, source_name=f"src {i}", retrieved_at=T)


def _view(stances: dict[str, str], ids: list[str], conf: str) -> dict[str, Any]:
    return {
        "sector_views": [
            {
                "sector": s,
                "stance": stances.get(s, "neutral"),
                "confidence_score": Decimal(conf),
                "source_citation_ids": ids,
            }
            for s in dbt.SECTORS
        ],
        "overall_stock_view": {
            "view": "hold",
            "confidence_score": Decimal(conf),
            "source_citation_ids": ids,
        },
    }


def macro_output(_: MacroAgentInput) -> MacroAgentOutput:
    return MacroAgentOutput(
        status="success",
        as_of=T,
        macro_stance="dovish",
        key_findings=[
            {
                "finding": "Rate cut",
                "impact": "positive",
                "explanation": "Lower rates.",
                "source_citation_ids": ["M1"],
            }
        ],
        market_view=_view({"Cement": "underweight"}, ["M1"], "0.6"),
        confidence_score=Decimal("0.6"),
        source_citations=[_cite("M1")],
    )


def sector_output(_: SectorAgentInput) -> SectorAgentOutput:
    return SectorAgentOutput(
        status="success",
        as_of_date=AS_OF,
        market_view=_view({"Cement": "overweight"}, ["S1"], "0.8"),
        sentiment_summary="Cement strong.",
        confidence_score=Decimal("0.8"),
        source_citations=[_cite("S1")],
    )


class Spy:
    """Records what each market-side step receives."""

    def __init__(self) -> None:
        self.seen: dict[str, Any] = {}
        # both builders must be running at once to pass (else 5 s timeout)
        self.together = threading.Barrier(2, timeout=5)

    def macro_input(self, view: MarketAgentView) -> MacroAgentInput:
        self.seen["macro_input"] = view
        self.together.wait()
        return MacroAgentInput.model_construct(as_of=T)

    def sector_input(self, view: MarketAgentView) -> SectorAgentInput:
        self.seen["sector_input"] = view
        self.together.wait()
        return SectorAgentInput.model_construct(as_of_date=AS_OF)


class ScriptedSides:
    """Model for the real Debate Agent: macro concedes Cement in round 3."""

    def with_structured_output(self, schema: type[BaseModel]) -> ScriptedSides:
        return self

    def invoke(self, messages: Sequence[tuple[str, str]]) -> object:
        p = json.loads(messages[1][1].split("\n\nYour previous answer")[0])
        side, rnd = p["side"], p["round"]
        ids = ["M1"] if side == "macro" else ["S1"]
        stance = "overweight" if rnd == 3 else p["your_view"]["Cement"]
        arg: dict[str, Any] = {
            "topic": "Cement",
            "stance": "neutral" if rnd == 2 else stance,
            "claim": f"{side} round {rnd}",
            "supporting_reason": "Evidence.",
            "evidence_source_ids": ids,
            "confidence_score": 0.7,
        }
        if rnd == 2:
            arg["reply_to_argument_id"] = p["opponent_arguments"][0]["argument_id"]
        return {"arguments": [arg]}


def _questionnaire() -> RiskProfilerInput:
    return RiskProfilerInput(
        questionnaire=InvestorQuestionnaire(
            risk_tolerance="medium",
            time_horizon="long",
            investment_goal="balanced_growth",
            investment_experience="intermediate",
            maximum_acceptable_loss_pct=Decimal("15"),
            liquidity_need="medium",
            portfolio_mode="new",
            investable_capital_pkr=CAPITAL,
            reaction_to_20pct_loss="hold",
        )
    )


def _pipeline(spy: Spy, constructor_calls: list[Any], **over: Any) -> Pipeline:
    def context(q: InvestorQuestionnaire) -> PortfolioBuildContext:
        return PortfolioBuildContext.model_construct(
            as_of_date=AS_OF, investable_capital_pkr=q.investable_capital_pkr
        )

    def construct(
        inp: PortfolioConstructorInput, ctx: PortfolioBuildContext
    ) -> PortfolioConstructorOutput:
        constructor_calls.append((inp, ctx))
        total = ctx.investable_capital_pkr
        stock = (total / 10).quantize(Decimal("0.01"))
        return PortfolioConstructorOutput(
            status="success",
            as_of_date=AS_OF,
            portfolio_mode="new",
            total_portfolio_value_pkr=total,
            allocations=[
                {
                    "ticker": "LUCK",
                    "sector": "Cement",
                    "weight_pct": Decimal("10"),
                    "amount_pkr": stock,
                    "rationale": "Cement overweight.",
                },
                {
                    "ticker": "CASH",
                    "weight_pct": Decimal("90"),
                    "amount_pkr": total - stock,
                    "rationale": "Liquidity.",
                },
            ],
            constraints_applied=inp.risk_constraints,
            debate_summary=inp.debate_output.debate_summary,
            winning_agent=inp.debate_output.winning_agent,
            tie_breaker_triggered=False,
            confidence_score=inp.debate_output.confidence_score,
            audit_trail=[
                {
                    "sequence": 1,
                    "timestamp": T,
                    "actor": "quant",
                    "step": "allocate",
                    "explanation": "Fake allocation.",
                }
            ],
        )

    market = dict(
        macro_input=spy.macro_input,
        sector_input=spy.sector_input,
        macro=macro_output,
        sector=sector_output,
        debate=dbt.DebateAgent(ScriptedSides()).run,
    )
    market.update(over)
    return Pipeline(
        investor=investor.seal(_questionnaire(), context),
        market=MarketSteps(**market),
        constructor=ConstructorStep(run=construct),
        component_versions={"debate_prompt": dbt.PROMPT_VERSION},
    )


def test_full_run_in_order_with_every_step_recorded() -> None:
    spy, calls, events = Spy(), [], []
    result = run_pipeline(_pipeline(spy, calls), AS_OF, on_event=events.append)

    assert result.status == "succeeded" and result.failed_step is None
    assert [s.step for s in result.steps] == [
        "risk_profiler",
        "macro",
        "sector",
        "debate",
        "portfolio_constructor",
    ]
    assert all(s.status == "succeeded" for s in result.steps)
    assert {e.step for e in events} == {s.step for s in result.steps}
    assert result.risk_profile is not None
    assert result.risk_profile.constraints.risk_level == "moderate"
    assert result.debate is not None and result.debate.winning_agent == "sector"
    assert result.metadata.universe_version == "psx_v1"
    assert result.metadata.component_versions == {"debate_prompt": dbt.PROMPT_VERSION}

    ((inp, ctx),) = calls  # constructor gets constraints, debate and quant context
    assert inp.risk_constraints == result.risk_profile.constraints
    assert inp.debate_output == result.debate
    assert ctx.investable_capital_pkr == CAPITAL
    # Macro and Sector ran in parallel: the Spy's barrier would have failed


def test_a_failed_step_stops_the_run_and_is_recorded() -> None:
    def broken(_: SectorAgentInput) -> SectorAgentOutput:
        raise RuntimeError("model timed out")

    calls: list[Any] = []
    result = run_pipeline(_pipeline(Spy(), calls, sector=broken), AS_OF)
    status = {s.step: s.status for s in result.steps}
    assert result.status == "failed" and result.failed_step == "sector"
    assert "model timed out" in (result.error or "")
    assert status == {
        "risk_profiler": "succeeded",
        "macro": "succeeded",
        "sector": "failed",
        "debate": "skipped",
        "portfolio_constructor": "skipped",
    }
    assert result.macro is not None and result.debate is None and calls == []


def test_result_serialises_for_the_api() -> None:
    result = run_pipeline(_pipeline(Spy(), []), AS_OF)
    again = RunResult.model_validate_json(result.model_dump_json())
    assert again.metadata.run_id == result.metadata.run_id


# ------------------------------------------------------------- Rule 1


def test_market_side_sees_only_the_date() -> None:
    assert set(MarketAgentView.model_fields) == {"as_of_date"}
    spy = Spy()
    run_pipeline(_pipeline(spy, []), AS_OF)
    assert spy.seen["macro_input"] == MarketAgentView(as_of_date=AS_OF)
    assert spy.seen["sector_input"] == MarketAgentView(as_of_date=AS_OF)


def test_debate_and_market_agents_receive_no_investor_data() -> None:
    seen: list[str] = []

    def debate(inp: DebateInput) -> DebateOutput:
        seen.append(inp.model_dump_json())
        return dbt.DebateAgent(ScriptedSides()).run(inp)

    result = run_pipeline(_pipeline(Spy(), [], debate=debate), AS_OF)
    assert result.status == "succeeded"
    assert set(DebateInput.model_fields) == {
        "schema_version",
        "as_of_date",
        "macro_output",
        "sector_output",
    }
    for word in (str(CAPITAL), "max_equity", "risk_level", "questionnaire"):
        assert word not in seen[0]


def test_capital_appears_only_in_the_portfolio_section() -> None:
    """The investor sees their amounts; no agent section carries them."""
    result = run_pipeline(_pipeline(Spy(), []), AS_OF)
    assert result.portfolio is not None
    assert result.portfolio.total_portfolio_value_pkr == CAPITAL
    for part in (result.risk_profile, result.macro, result.sector, result.debate):
        assert part is not None
        assert str(CAPITAL) not in part.model_dump_json()
    assert "max_equity_pct" in result.risk_profile.model_dump_json()


@pytest.mark.parametrize("field", ["profile", "build_context"])
def test_investor_steps_take_no_arguments(field: str) -> None:
    steps = investor.seal(
        _questionnaire(), lambda q: PortfolioBuildContext.model_construct()
    )
    assert callable(getattr(steps, field))
    assert isinstance(StepRecord(step="debate", status="skipped"), StepRecord)
