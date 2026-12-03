"""Tests for app/agents/debate.py with a scripted fake model (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import BaseModel

from app.agents import debate as dbt
from app.schemas.common import SourceCitation
from app.schemas.debate import DebateInput
from app.schemas.macro import MacroAgentOutput
from app.schemas.sector import SectorAgentOutput

AS_OF = date(2026, 11, 2)
T = datetime(2026, 11, 2, 9, tzinfo=timezone.utc)


def _cite(i: str) -> SourceCitation:
    return SourceCitation(source_id=i, source_name=f"src {i}", retrieved_at=T)


def _view(
    stances: dict[str, str], overall: str, ids: list[str], conf: str = "0.6"
) -> dict[str, Any]:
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
            "view": overall,
            "confidence_score": Decimal(conf),
            "source_citation_ids": ids,
        },
    }


def _input(
    macro: dict[str, str], sector: dict[str, str], m_overall="hold", s_overall="hold"
) -> DebateInput:
    m = MacroAgentOutput(
        status="success",
        as_of=T,
        macro_stance="dovish",
        key_findings=[
            {
                "finding": "Policy rate cut",
                "impact": "positive",
                "explanation": "Lower rates.",
                "source_citation_ids": ["M1"],
            }
        ],
        market_view=_view(macro, m_overall, ["M1"], "0.6"),
        confidence_score=Decimal("0.6"),
        source_citations=[_cite("M1"), _cite("M2")],
    )
    s = SectorAgentOutput(
        status="success",
        as_of_date=AS_OF,
        market_view=_view(sector, s_overall, ["S1"], "0.8"),
        sentiment_summary="Cement sales strong.",
        confidence_score=Decimal("0.8"),
        source_citations=[_cite("S1"), _cite("S2")],
    )
    return DebateInput(as_of_date=AS_OF, macro_output=m, sector_output=s)


Script = Callable[[dict[str, Any], int], dict[str, Any]]


class FakeModel:
    """Answers each call with script(payload, attempt) and records payloads."""

    def __init__(self, script: Script) -> None:
        self.script = script
        self.calls: list[dict[str, Any]] = []
        self.systems: list[str] = []

    def with_structured_output(self, schema: type[BaseModel]) -> FakeModel:
        assert schema is dbt.DraftRound
        return self

    def invoke(self, messages: Sequence[tuple[str, str]]) -> object:
        system, human = messages[0][1], messages[1][1]
        payload = json.loads(human.split("\n\nYour previous answer")[0])
        attempt = 2 if "broke the protocol" in human else 1
        self.calls.append(payload)
        self.systems.append(system)
        return self.script(payload, attempt)


def _arg(
    topic: str, stance: str, claim: str, ids: list[str], **kw: Any
) -> dict[str, Any]:
    return {
        "topic": topic,
        "stance": stance,
        "claim": claim,
        "supporting_reason": "Because the evidence says so.",
        "evidence_source_ids": ids,
        "confidence_score": kw.pop("conf", 0.7),
        **kw,
    }


def cement_script(macro_concedes: bool, bad_round2: str | None = None) -> Script:
    """Macro says underweight Cement, Sector says overweight."""

    def script(p: dict[str, Any], attempt: int) -> dict[str, Any]:
        side, rnd = p["side"], p["round"]
        ids = ["M1"] if side == "macro" else ["S1"]
        if rnd == 1:
            stance = p["your_view"]["Cement"]
            return {"arguments": [_arg("Cement", stance, f"{side} cement case", ids)]}
        if rnd == 2:
            target = p["opponent_arguments"][0]["argument_id"]
            if bad_round2 == side and attempt == 1:
                return {"arguments": [_arg("Cement", "neutral", "rebut", ids)]}
            if bad_round2 == f"{side}-always":
                return {
                    "arguments": [
                        _arg(
                            "Cement",
                            "neutral",
                            f"{side} cement case",
                            ids,
                            reply_to_argument_id=target,
                        )
                    ]
                }
            return {
                "arguments": [
                    _arg(
                        "Cement",
                        "neutral",
                        f"{side} rebuts",
                        ids,
                        reply_to_argument_id=target,
                    )
                ]
            }
        final = "overweight" if side == "sector" or macro_concedes else "underweight"
        return {
            "arguments": [
                _arg(
                    "Cement",
                    final,
                    f"{side} final",
                    ids,
                    conf=0.9 if side == "sector" else 0.5,
                )
            ]
        }

    return script


def test_agreement_needs_no_model_calls() -> None:
    model = FakeModel(lambda p, a: pytest.fail("no call expected"))
    out = dbt.DebateAgent(model).run(_input({}, {}))
    assert out.winning_agent == "consensus" and out.unresolved_sectors == []
    assert len(out.arguments) == 14 and model.calls == []
    assert out.market_view.sector_views[0].confidence_score == Decimal("0.70")
    assert out.confidence_score == Decimal("0.70")
    assert "No debate was needed" in out.debate_summary


def test_resolved_debate_has_nothing_unresolved() -> None:
    out = dbt.DebateAgent(FakeModel(cement_script(macro_concedes=True))).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert out.unresolved == [] and out.unresolved_sectors == []


def test_dispute_resolved_when_one_side_concedes() -> None:
    model = FakeModel(cement_script(macro_concedes=True))
    out = dbt.DebateAgent(model).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert len(model.calls) == 6  # 3 rounds x 2 sides
    assert out.winning_agent == "sector" and out.unresolved_sectors == []
    cement = next(v for v in out.market_view.sector_views if v.sector == "Cement")
    assert cement.stance == "overweight"
    assert cement.confidence_score == Decimal("0.70")  # (0.5 + 0.9) / 2
    assert set(cement.source_citation_ids) == {"M1", "S1"}
    rounds = [(a.round_number, a.agent) for a in out.arguments]
    assert rounds == [
        (1, "macro"),
        (1, "sector"),
        (2, "macro"),
        (2, "sector"),
        (3, "macro"),
        (3, "sector"),
    ]
    r2 = [a for a in out.arguments if a.round_number == 2]
    assert r2[0].reply_to_argument_id == "R1-sector-1"
    assert r2[1].reply_to_argument_id == "R1-macro-1"
    assert out.warnings == []
    assert "1 resolved (Cement)" in out.debate_summary


def test_unresolved_sector_goes_to_the_tie_breaker() -> None:
    out = dbt.DebateAgent(FakeModel(cement_script(macro_concedes=False))).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert out.unresolved_sectors == ["Cement"]
    assert out.winning_agent == "mixed"
    cement = next(v for v in out.market_view.sector_views if v.sector == "Cement")
    assert (cement.stance, cement.confidence_score) == ("neutral", Decimal("0.50"))
    # quant gets both sides' final positions, not just the placeholder
    (item,) = out.unresolved
    assert item.topic == "Cement"
    assert (item.macro.stance, item.macro.confidence_score) == (
        "underweight",
        Decimal("0.50"),
    )
    assert (item.sector.stance, item.sector.confidence_score) == (
        "overweight",
        Decimal("0.90"),
    )
    assert item.macro.source_citation_ids == ["M1"]
    assert item.sector.source_citation_ids == ["S1"]


def test_restating_in_round_2_is_reprompted_once() -> None:
    model = FakeModel(cement_script(macro_concedes=True, bad_round2="macro"))
    out = dbt.DebateAgent(model).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert len(model.calls) == 7  # one re-prompt
    assert out.warnings == []


def test_repeated_violation_is_recorded_and_dropped() -> None:
    model = FakeModel(cement_script(macro_concedes=True, bad_round2="macro-always"))
    out = dbt.DebateAgent(model).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert any("Round 2 protocol violation by macro" in w for w in out.warnings)
    assert not any(a.round_number == 2 and a.agent == "macro" for a in out.arguments)


def test_a_side_cannot_cite_the_other_sides_sources() -> None:
    def script(p: dict[str, Any], attempt: int) -> dict[str, Any]:
        base = cement_script(macro_concedes=True)(p, attempt)
        if p["side"] == "macro" and p["round"] == 1:
            base["arguments"][0]["evidence_source_ids"] = ["S1"]
        return base

    out = dbt.DebateAgent(FakeModel(script)).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    assert any("not in your_source_ids" in w for w in out.warnings)
    assert not any(a.agent == "macro" and a.round_number == 1 for a in out.arguments)
    # nothing of macro's to rebut, so sector skips round 2
    assert not any(a.agent == "sector" and a.round_number == 2 for a in out.arguments)


def test_unresolved_overall_view_is_flagged() -> None:
    def script(p: dict[str, Any], attempt: int) -> dict[str, Any]:
        side, rnd = p["side"], p["round"]
        ids = ["M1"] if side == "macro" else ["S1"]
        stance = p["your_view"]["overall"]
        if rnd == 2:
            t = p["opponent_arguments"][0]["argument_id"]
            return {
                "arguments": [
                    _arg("overall", stance, "no", ids, reply_to_argument_id=t)
                ]
            }
        return {"arguments": [_arg("overall", stance, f"{side} {rnd}", ids)]}

    out = dbt.DebateAgent(FakeModel(script)).run(
        _input({}, {}, m_overall="reduce", s_overall="increase")
    )
    assert out.market_view.overall_stock_view.view == "hold"
    assert out.unresolved_sectors == []
    (item,) = out.unresolved
    assert (item.topic, item.macro.stance, item.sector.stance) == (
        "overall",
        "reduce",
        "increase",
    )
    assert any("overall market view was not resolved" in w for w in out.warnings)


def test_model_never_sees_investor_information() -> None:
    """Rule 1: what each side receives has only market fields."""
    model = FakeModel(cement_script(macro_concedes=True))
    dbt.DebateAgent(model).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    allowed = {
        "side",
        "round",
        "disputed",
        "your_view",
        "opponent_view",
        "your_analysis",
        "your_source_ids",
        "opponent_arguments",
        "your_previous_arguments",
    }
    for payload in model.calls:
        assert set(payload) == allowed
    text = json.dumps(model.calls)
    for word in (
        "max_equity",
        "min_liquidity",
        "risk_level",
        "capital",
        "questionnaire",
    ):
        assert word not in text
    template = dbt.PROMPT_FILE.read_text(encoding="utf-8")
    for system in model.systems:  # the fixed prompt, filled with side and round only
        assert system.startswith(template.split("{side}")[0])


def test_prompt_file_fills_every_placeholder() -> None:
    text = dbt.PROMPT_FILE.read_text(encoding="utf-8")
    filled = text.format(side="macro", round_number=1, round_instructions="x")
    assert "{" not in filled and dbt.PROMPT_VERSION in dbt.PROMPT_FILE.stem


def test_draft_topic_is_one_flat_enum() -> None:
    """Groq rejects a union of literal types in structured output."""
    topic = dbt.DraftArgument.model_json_schema()["properties"]["topic"]
    assert "anyOf" not in topic
    assert topic["enum"] == [*dbt.SECTORS, "overall"]


def test_unresolved_entries_are_checked() -> None:
    from pydantic import ValidationError

    from app.schemas.debate import UnresolvedProposition

    side = {"confidence_score": Decimal("0.5"), "source_citation_ids": ["M1"]}
    with pytest.raises(ValidationError, match="does not fit"):
        UnresolvedProposition(
            topic="Cement",
            macro={**side, "stance": "reduce"},
            sector={**side, "stance": "overweight"},
        )
    with pytest.raises(ValidationError, match="both sides agree"):
        UnresolvedProposition(
            topic="overall",
            macro={**side, "stance": "hold"},
            sector={**side, "stance": "hold"},
        )


def test_unresolved_must_match_unresolved_sectors() -> None:
    from pydantic import ValidationError

    from app.schemas.debate import DebateOutput

    out = dbt.DebateAgent(FakeModel(cement_script(macro_concedes=False))).run(
        _input({"Cement": "underweight"}, {"Cement": "overweight"})
    )
    data = out.model_dump()
    data["unresolved_sectors"] = []
    with pytest.raises(ValidationError, match="list different sectors"):
        DebateOutput.model_validate(data)
