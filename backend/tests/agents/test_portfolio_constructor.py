"""Portfolio Constructor: quant numbers + one guarded prose call. All offline."""

from __future__ import annotations

import ast
import json
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.agents import portfolio_constructor as pc
from app.quant.allocation import allocate_new_portfolio
from app.quant.params import load_allocation_params
from app.quant.portfolio_output import (
    METRICS_WARNING,
    build_new_portfolio_output,
)
from app.quant.universe import load_universe
from app.schemas.common import SourceCitation
from app.schemas.debate import (
    DebateArgument,
    DebateOutput,
    SidePosition,
    UnresolvedProposition,
)
from app.schemas.market_view import (
    MarketView,
    OverallStockView,
    SectorMarketView,
)
from app.schemas.portfolio import (
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PortfolioConstructorOutput,
    PricedExistingHolding,
)
from app.schemas.risk_profiler import RiskConstraints

AS_OF = date(2026, 12, 3)
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 3, 10, 5, tzinfo=UTC)
CAPITAL = "1234567.89"
SECTORS = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)
PARAMS = load_allocation_params()
UNIVERSE = load_universe()
CITATIONS = [
    SourceCitation(
        source_id=sid,
        source_name=f"synthetic test source {sid}",
        retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    for sid in ("S1", "M1", "K1")
]
SUMMARY = (
    "The Macro and Sector agents mostly agreed, and the portfolio follows their views."
)


# ------------------------------------------------------------------ fixtures


def _constraints(flags: list[str] | None = None) -> RiskConstraints:
    return RiskConstraints(
        risk_level="moderate",
        max_equity_pct=Decimal(60),
        min_liquidity_pct=Decimal(20),
        max_single_stock_pct=Decimal(10),
        max_sector_pct=Decimal(20),
        time_horizon="medium",
        behavioral_flags=flags or [],
    )


def _debate(
    unresolved: tuple[tuple[str, str, str, str, str], ...] = (),
) -> DebateOutput:
    return DebateOutput(
        status="success",
        as_of_date=AS_OF,
        debate_summary="The Macro and Sector views agreed on 7 of 7 propositions.",
        arguments=[
            DebateArgument(
                argument_id="A1",
                round_number=1,
                agent="macro",
                claim="synthetic claim",
                supporting_reason="synthetic reason",
            )
        ],
        market_view=MarketView(
            sector_views=[
                SectorMarketView(
                    sector=s,
                    stance="neutral",
                    confidence_score=Decimal("0.5"),
                    source_citation_ids=["S1"],
                )
                for s in SECTORS
            ],
            overall_stock_view=OverallStockView(
                view="hold", confidence_score=Decimal("0.5"), source_citation_ids=["S1"]
            ),
        ),
        winning_agent="mixed" if unresolved else "consensus",
        unresolved_sectors=[u[0] for u in unresolved if u[0] != "overall"],
        unresolved=[
            UnresolvedProposition(
                topic=topic,
                macro=SidePosition(
                    stance=m, confidence_score=Decimal(mc), source_citation_ids=["M1"]
                ),
                sector=SidePosition(
                    stance=s, confidence_score=Decimal(sc), source_citation_ids=["K1"]
                ),
            )
            for topic, m, mc, s, sc in unresolved
        ],
        confidence_score=Decimal("0.62"),
        source_citations=CITATIONS,
    )


def _input(
    debate: DebateOutput | None = None, constraints: RiskConstraints | None = None
) -> PortfolioConstructorInput:
    return PortfolioConstructorInput(
        as_of_date=AS_OF,
        risk_constraints=constraints or _constraints(),
        debate_output=debate or _debate(),
    )


def _context(capital: str = CAPITAL) -> PortfolioBuildContext:
    return PortfolioBuildContext(
        as_of_date=AS_OF, portfolio_mode="new", investable_capital_pkr=Decimal(capital)
    )


Script = Callable[[dict[str, Any]], object]


class FakeModel:
    """Answers with script(payload); records every message it was sent."""

    def __init__(self, script: Script) -> None:
        self.script = script
        self.systems: list[str] = []
        self.humans: list[str] = []

    def with_structured_output(self, schema: type[BaseModel]) -> FakeModel:
        assert schema is pc.ConstructorProse
        return self

    def invoke(self, messages: Sequence[tuple[str, str]]) -> object:
        self.systems.append(messages[0][1])
        self.humans.append(messages[1][1])
        return self.script(json.loads(messages[1][1]))

    @property
    def calls(self) -> int:
        return len(self.humans)

    @property
    def payload(self) -> dict[str, Any]:
        return json.loads(self.humans[-1])


def _clocks() -> Callable[[], datetime]:
    """First call NOW (quant entries), then LATER (the prose entry)."""
    times: Iterator[datetime] = iter([NOW, LATER])
    return lambda: next(times)


def _constructor(model: FakeModel, **kwargs: Any) -> pc.PortfolioConstructor:
    kwargs.setdefault("universe", UNIVERSE)
    return pc.PortfolioConstructor(
        model, now=_clocks(), model_id="fake:test", params=PARAMS, **kwargs
    )


def _clean_rationale(line: dict[str, Any], payload: dict[str, Any]) -> str:
    if line["sector"] is None:
        floor = payload["constraints"]["min_liquidity_pct"]
        return f"CASH is {line['weight_pct']}% of the portfolio, above the {floor}% minimum."
    total = payload["sector_totals_pct"][line["sector"]]
    return (
        f"{line['ticker']} is {line['weight_pct']}% of the portfolio. "
        f"It is part of the {total}% in {line['sector']}."
    )


def clean(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "debate_summary": SUMMARY,
        "rationales": {
            line["ticker"]: _clean_rationale(line, payload) for line in payload["lines"]
        },
    }


def _base(
    inp: PortfolioConstructorInput | None = None,
    ctx: PortfolioBuildContext | None = None,
) -> PortfolioConstructorOutput:
    """The deterministic output the constructor must start from."""
    inp = inp or _input()
    ctx = ctx or _context()
    result = allocate_new_portfolio(
        inp.risk_constraints, inp.debate_output, UNIVERSE, AS_OF, PARAMS
    )
    return build_new_portfolio_output(
        result, inp.risk_constraints, inp.debate_output, ctx, UNIVERSE, NOW
    )


def _run(
    model: FakeModel, inp: PortfolioConstructorInput | None = None
) -> PortfolioConstructorOutput:
    return _constructor(model).run(inp or _input(), _context())


def _prose_warnings(out: PortfolioConstructorOutput) -> list[str]:
    return [w for w in out.warnings if w.startswith("Portfolio Constructor prose")]


# --------------------------------------------------------------- acceptance


def test_clean_prose_accepted_numbers_unchanged() -> None:
    model = FakeModel(clean)
    out = _run(model)
    base = _base()
    expected = clean(model.payload)

    assert model.calls == 1
    assert out.debate_summary == SUMMARY
    assert {a.ticker: a.rationale for a in out.allocations} == expected["rationales"]
    # Every number is quant's.
    assert [
        (a.ticker, a.sector, a.weight_pct, a.amount_pkr) for a in out.allocations
    ] == [(a.ticker, a.sector, a.weight_pct, a.amount_pkr) for a in base.allocations]
    assert out.total_portfolio_value_pkr == Decimal(CAPITAL)
    assert out.warnings == [METRICS_WARNING]
    assert out.audit_trail[:-1] == base.audit_trail

    last = out.audit_trail[-1]
    n = len(out.allocations) + 1
    assert last.actor == "portfolio_constructor"
    assert last.step == "prose"
    assert last.sequence == base.audit_trail[-1].sequence + 1
    assert last.timestamp == LATER
    assert "fake:test" in last.explanation
    assert pc.PROMPT_VERSION in last.explanation
    assert f"{n} of {n} fields kept the model's text, 0 kept" in last.explanation


def test_valid_rationale_list_converts_by_ticker() -> None:
    prose = pc.ConstructorProse.model_validate(
        {
            "debate_summary": SUMMARY,
            "rationales": [
                {"ticker": "AAA", "rationale": "First rationale."},
                {"ticker": "CASH", "rationale": "Cash rationale."},
            ],
        }
    )

    assert prose.by_ticker() == {
        "AAA": "First rationale.",
        "CASH": "Cash rationale.",
    }


def test_trailing_zero_equivalent_accepted() -> None:
    def short_form(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        for line in payload["lines"]:
            pct = Decimal(line["weight_pct"]).normalize()  # 2.50 -> 2.5, 55.00 -> 55
            answer["rationales"][line["ticker"]] = (
                f"{line['ticker']} is {pct:f}% of the portfolio."
            )
        return answer

    model = FakeModel(short_form)
    out = _run(model)
    assert _prose_warnings(out) == []
    first = out.allocations[0]
    assert (
        first.rationale
        == f"{first.ticker} is {first.weight_pct.normalize():f}% of the portfolio."
    )
    assert first.weight_pct == Decimal("2.50") and "2.5%" in first.rationale


# ---------------------------------------------------------------- rejection


def test_invented_number_rejected_per_field() -> None:
    def invent(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        first = payload["lines"][0]["ticker"]
        answer["rationales"][first] += " It could return 12% next year."
        answer["debate_summary"] = "After three rounds the agents agreed."
        return answer

    model = FakeModel(invent)
    out = _run(model)
    base = _base()
    first = base.allocations[0].ticker

    assert model.calls == 1  # no retry
    assert out.debate_summary == base.debate_summary
    assert out.allocations[0].rationale == base.allocations[0].rationale
    assert (
        out.allocations[1].rationale
        == clean(model.payload)["rationales"][out.allocations[1].ticker]
    )
    warnings = _prose_warnings(out)
    assert len(warnings) == 2
    assert "debate_summary" in warnings[0] and "'three'" in warnings[0]
    assert f"rationales[{first}]" in warnings[1] and "'12'" in warnings[1]
    n = len(out.allocations) + 1
    assert (
        f"{n - 2} of {n} fields kept the model's text, 2 kept"
        in out.audit_trail[-1].explanation
    )


@pytest.mark.parametrize("change", ["drop_cash", "extra_ticker"])
def test_wrong_ticker_set_rejects_all_rationales(change: str) -> None:
    def wrong(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        if change == "drop_cash":
            del answer["rationales"]["CASH"]
        else:
            answer["rationales"]["ZZZ"] = "A stock the model picked."
        return answer

    model = FakeModel(wrong)
    out = _run(model)
    base = _base()
    assert out.debate_summary == SUMMARY  # the summary field still passes
    assert [a.rationale for a in out.allocations] == [
        a.rationale for a in base.allocations
    ]
    [warning] = _prose_warnings(out)
    assert "rationales kept the deterministic text" in warning
    assert ("'CASH'" if change == "drop_cash" else "'ZZZ'") in warning


def test_duplicate_rationale_ticker_keeps_deterministic_rationales() -> None:
    def duplicate(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        ticker = payload["lines"][0]["ticker"]
        answer["rationales"] = [
            {"ticker": line["ticker"], "rationale": answer["rationales"][line["ticker"]]}
            for line in payload["lines"]
        ]
        answer["rationales"].append(
            {"ticker": ticker, "rationale": "Duplicate rationale."}
        )
        return answer

    model = FakeModel(duplicate)
    out = _run(model)
    base = _base()

    assert model.calls == 1
    assert [line.rationale for line in out.allocations] == [
        line.rationale for line in base.allocations
    ]
    [warning] = _prose_warnings(out)
    assert "duplicates" in warning
    assert f"'{out.allocations[0].ticker}'" in warning


def test_mention_of_ticker_outside_portfolio_rejected() -> None:
    gone = UNIVERSE.equities[0].ticker
    universe = replace(
        UNIVERSE,
        equities=tuple(
            replace(e, listed_from=date(2030, 1, 1)) if e.ticker == gone else e
            for e in UNIVERSE.equities
        ),
    )

    def mention(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        answer["rationales"]["CASH"] += f" Consider {gone} later."
        return answer

    model = FakeModel(mention)
    out = _constructor(model, universe=universe).run(_input(), _context())
    assert gone not in [a.ticker for a in out.allocations]
    assert gone not in json.dumps(model.payload)
    [warning] = _prose_warnings(out)
    assert "rationales[CASH]" in warning and gone in warning


def test_empty_text_rejected() -> None:
    def blank(payload: dict[str, Any]) -> dict[str, Any]:
        answer = clean(payload)
        answer["debate_summary"] = "   "
        return answer

    out = _run(FakeModel(blank))
    assert out.debate_summary == _base().debate_summary
    [warning] = _prose_warnings(out)
    assert "debate_summary" in warning and "empty text" in warning


def test_invalid_answer_keeps_all_deterministic_text() -> None:
    model = FakeModel(lambda payload: {"debate_summary": SUMMARY})  # no rationales
    out = _run(model)
    base = _base()
    assert model.calls == 1
    assert out.debate_summary == base.debate_summary
    assert [a.rationale for a in out.allocations] == [
        a.rationale for a in base.allocations
    ]
    [warning] = _prose_warnings(out)
    assert "all fields" in warning and "failed validation" in warning


def test_model_raises_keeps_deterministic_output() -> None:
    def boom(payload: dict[str, Any]) -> object:
        raise RuntimeError("provider down")

    model = FakeModel(boom)
    out = _run(model)
    base = _base()

    assert model.calls == 1
    assert out.model_dump(exclude={"audit_trail", "warnings"}) == base.model_dump(
        exclude={"audit_trail", "warnings"}
    )
    assert out.audit_trail[:-1] == base.audit_trail
    [warning] = _prose_warnings(out)
    assert "model call failed (RuntimeError)" in warning
    n = len(out.allocations) + 1
    assert (
        f"0 of {n} fields kept the model's text, {n} kept"
        in out.audit_trail[-1].explanation
    )
    assert "model call failed" in out.audit_trail[-1].explanation


def test_exactly_one_call_even_when_everything_fails() -> None:
    def all_bad(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "debate_summary": "Returns of 99% are likely.",
            "rationales": {line["ticker"]: "Up 42% soon." for line in payload["lines"]},
        }

    model = FakeModel(all_bad)
    out = _run(model)
    assert model.calls == 1
    assert len(_prose_warnings(out)) == len(out.allocations) + 1


# ---------------------------------------------------------------- isolation


def test_payload_has_no_capital_amount_holdings_or_profile() -> None:
    flag = "synthetic_flag_panic_seller"
    model = FakeModel(clean)
    out = _constructor(model).run(_input(constraints=_constraints([flag])), _context())
    sent = model.systems[0] + model.humans[0]
    payload = model.payload

    def keys(node: object) -> Iterator[str]:
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    all_keys = set(keys(payload))
    forbidden_keys = {
        "investable_capital_pkr",
        "total_portfolio_value_pkr",
        "amount_pkr",
        "existing_holdings",
        "holding_actions",
        "behavioral_flags",
        "questionnaire",
    }
    assert not all_keys & forbidden_keys
    assert not any("amount" in k or "capital" in k or "holding" in k for k in all_keys)
    assert set(payload) == {
        "lines",
        "sector_totals_pct",
        "constraints",
        "debate_summary",
        "tie_breaks",
    }
    assert set(payload["constraints"]) == {
        "risk_level",
        "time_horizon",
        "max_equity_pct",
        "min_liquidity_pct",
        "max_single_stock_pct",
        "max_sector_pct",
    }
    assert CAPITAL not in sent and "1234567" not in sent
    for line in out.allocations:
        assert str(line.amount_pkr) not in sent
    assert flag not in sent


def test_module_does_not_import_investor_profile() -> None:
    tree = ast.parse(Path(pc.__file__).read_text(encoding="utf-8"))
    banned_names = {"RiskProfilerInput", "InvestorQuestionnaire", "ExistingHolding"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert not module.endswith("schemas.investor"), module
            assert not module.endswith("schemas.risk_profiler"), module
            assert not {a.name for a in node.names} & banned_names
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.endswith("schemas.investor"), alias.name
                assert not alias.name.endswith("schemas.risk_profiler"), alias.name


# ------------------------------------------------------ validity, determinism


def test_output_validates() -> None:
    out = _run(FakeModel(clean))
    assert PortfolioConstructorOutput.model_validate(out.model_dump()) == out
    assert [e.sequence for e in out.audit_trail] == list(
        range(1, len(out.audit_trail) + 1)
    )


def test_same_fake_model_same_output() -> None:
    first = _run(FakeModel(clean))
    second = _run(FakeModel(clean))
    assert first == second
    assert first.model_dump_json() == second.model_dump_json()


def test_rebalance_mode_builds_actions_without_calling_model() -> None:
    context = PortfolioBuildContext(
        as_of_date=AS_OF,
        portfolio_mode="rebalance",
        investable_capital_pkr=Decimal("1000000"),
        existing_holdings=[
            PricedExistingHolding(
                ticker=UNIVERSE.tickers()[0],
                quantity=Decimal(5000),
                current_price_pkr=Decimal(20),
                price_source_citation_id="P1",
                must_keep=True,
            )
        ],
        source_citations=[
            SourceCitation(
                source_id="P1",
                source_name="synthetic price",
                retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
        ],
    )
    model = FakeModel(clean)
    called: list[tuple[str, date]] = []

    def lookup(ticker: str, as_of: date) -> Decimal:
        called.append((ticker, as_of))
        return Decimal("20")

    out = _constructor(model, price_lookup=lookup).run(_input(), context)
    assert model.calls == 0
    assert out.portfolio_mode == "rebalance"
    assert out.total_portfolio_value_pkr == Decimal("1100000")
    action = next(a for a in out.holding_actions if a.ticker == UNIVERSE.tickers()[0])
    assert action.current_quantity == Decimal(5000)
    assert action.recommended_quantity >= action.current_quantity
    assert "must_keep" in " ".join(e.explanation for e in out.audit_trail)
    assert called


def test_tie_break_case() -> None:
    debate = _debate(
        unresolved=(
            ("Cement", "underweight", "0.6", "overweight", "0.9"),
            ("overall", "hold", "0.7", "reduce", "0.4"),
        )
    )
    inp = _input(debate)
    model = FakeModel(clean)
    out = _run(model, inp)
    base = _base(inp)

    result = allocate_new_portfolio(
        inp.risk_constraints, debate, UNIVERSE, AS_OF, PARAMS
    )
    assert model.payload["tie_breaks"] == [tb.explanation for tb in result.tie_breaks]
    assert len(model.payload["tie_breaks"]) == 2
    assert out.tie_breaker_triggered is True
    assert out.tie_breaker_reason == base.tie_breaker_reason
    assert out.unresolved_sectors_resolved == ["Cement", "overall"]
    assert out.winning_agent == "mixed"
    assert _prose_warnings(out) == []
    ties = [e for e in out.audit_trail if e.step == "tie_break"]
    assert [e.source_citation_ids for e in ties] == [["M1"], ["K1"]]
    assert out.audit_trail[-1].step == "prose"


# -------------------------------------------------------------------- guard


def test_extract_numbers() -> None:
    found = pc.extract_numbers(
        "1,000 and 2.50% then twenty-five, Ninety, one hundred, often someone, 7."
    )
    assert [v for _, v in found] == [
        Decimal(1000),
        Decimal("2.50"),
        Decimal(7),
        Decimal(25),
        Decimal(90),
        Decimal(100),
    ]
    assert Decimal("2.5") in {Decimal("2.50")}


def test_check_text_ignores_tickers_and_allows_digit_free_text() -> None:
    allowed = [Decimal("2.50")]
    assert pc.check_text("A steady bank holding.", allowed, [], []) is None
    assert pc.check_text("X1Y is 2.5%.", allowed, [], ["X1Y"]) is None
    assert pc.check_text("X1Y is 2.5%.", allowed, [], []) is not None


def test_prompt_file_is_versioned_and_sent_as_system() -> None:
    assert pc.PROMPT_FILE.stem == pc.PROMPT_VERSION
    model = FakeModel(clean)
    _run(model)
    assert model.systems == [pc.PROMPT_FILE.read_text(encoding="utf-8")]
