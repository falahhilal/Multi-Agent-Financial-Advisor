from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.allocation import AllocationResult, allocate_new_portfolio  # noqa: E402
from app.quant.constraint_solver import Holding, rebalance  # noqa: E402
from app.quant.params import load_allocation_params  # noqa: E402
from app.quant.portfolio_output import (  # noqa: E402
    METRICS_WARNING,
    PortfolioOutputError,
    build_new_portfolio_output,
    build_rebalance_portfolio_output,
)
from app.quant.universe import CashEntry, Equity, Universe, load_universe  # noqa: E402
from app.schemas.common import SourceCitation  # noqa: E402
from app.schemas.debate import (  # noqa: E402
    DebateArgument,
    DebateOutput,
    SidePosition,
    UnresolvedProposition,
)
from app.schemas.market_view import MarketView, OverallStockView, SectorMarketView  # noqa: E402
from app.schemas.portfolio import (  # noqa: E402
    PortfolioBuildContext,
    PortfolioConstructorOutput,
    PricedExistingHolding,
)
from app.schemas.risk_profiler import RiskConstraints  # noqa: E402

AS_OF = date(2026, 12, 3)
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
SECTORS = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)
SECTOR_STANCES = ("underweight", "neutral", "overweight")
OVERALL_STANCES = ("reduce", "hold", "increase")
PARAMS = load_allocation_params()
UNIVERSE = load_universe()  # the committed psx_v1.yaml
CITATIONS = [
    SourceCitation(
        source_id=sid,
        source_name=f"synthetic test source {sid}",
        retrieved_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    for sid in ("S1", "M1", "K1")
]

# (topic, macro stance, macro confidence, sector stance, sector confidence)
Unresolved = tuple[str, str, str, str, str]


def _constraints(
    max_equity: str = "60",
    min_liquidity: str = "20",
    max_single: str = "10",
    max_sector: str = "20",
) -> RiskConstraints:
    return RiskConstraints(
        risk_level="moderate",
        max_equity_pct=Decimal(max_equity),
        min_liquidity_pct=Decimal(min_liquidity),
        max_single_stock_pct=Decimal(max_single),
        max_sector_pct=Decimal(max_sector),
        time_horizon="medium",
    )


def _debate(
    sectors: dict[str, tuple[str, str]] | None = None,
    overall: str = "hold",
    unresolved: tuple[Unresolved, ...] = (),
) -> DebateOutput:
    """Unresolved macro sides cite M1, sector sides cite K1; everything else S1."""
    sectors = sectors or {}
    return DebateOutput(
        status="success",
        as_of_date=AS_OF,
        debate_summary="synthetic debate summary",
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
                    stance=sectors.get(s, ("neutral", "0.5"))[0],
                    confidence_score=Decimal(sectors.get(s, ("neutral", "0.5"))[1]),
                    source_citation_ids=["S1"],
                )
                for s in SECTORS
            ],
            overall_stock_view=OverallStockView(
                view=overall, confidence_score=Decimal("0.5"), source_citation_ids=["S1"]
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


def _context(capital: str = "1000000", as_of: date = AS_OF) -> PortfolioBuildContext:
    return PortfolioBuildContext(
        as_of_date=as_of, portfolio_mode="new", investable_capital_pkr=Decimal(capital)
    )


def _build(
    result: AllocationResult,
    constraints: RiskConstraints | None = None,
    debate: DebateOutput | None = None,
    context: PortfolioBuildContext | None = None,
    universe: Universe = UNIVERSE,
    now: datetime = NOW,
) -> PortfolioConstructorOutput:
    return build_new_portfolio_output(
        result,
        constraints or _constraints(),
        debate or _debate(),
        context or _context(),
        universe,
        now,
    )


def _allocate(
    constraints: RiskConstraints | None = None,
    debate: DebateOutput | None = None,
    universe: Universe = UNIVERSE,
) -> AllocationResult:
    return allocate_new_portfolio(
        constraints or _constraints(), debate or _debate(), universe, AS_OF, PARAMS
    )


def _line(output: PortfolioConstructorOutput, ticker: str):
    return next(a for a in output.allocations if a.ticker == ticker)


# ---------------------------------------------------------------- hand example

SMALL_UNIVERSE = Universe(
    version="test_v0",
    equities=(
        Equity("AAA", "Synthetic A", "Cement", 500, None, None, True),
        Equity("BBB", "Synthetic B", "Textile", 500, None, None, True),
        Equity("CCC", "Synthetic C", "Textile", 500, None, None, True),
    ),
    cash=CashEntry("CASH"),
)


def _small_result(weights: dict[str, int]) -> AllocationResult:
    return AllocationResult(
        weights_bp=weights,
        tie_breaks=(),
        spill_events=0,
        audit_notes=("Synthetic budget note.", "CASH is 62.5%: synthetic."),
        params_version="allocation_test",
        universe_version="test_v0",
    )


def test_hand_example_exact_paisa() -> None:
    # 100000.07 PKR = 10,000,007 paisa.
    # AAA 2500 bp: floor(2500 * 10000007 / 10000) = floor(2500001.75) = 2500001 -> 25000.01
    # BBB 1250 bp: floor(1250 * 10000007 / 10000) = floor(1250000.875) = 1250000 -> 12500.00
    # CCC 0 bp: skipped. CASH = 10000007 - 3750001 = 6250006 -> 62500.06
    result = _small_result({"AAA": 2500, "BBB": 1250, "CCC": 0, "CASH": 6250})
    out = _build(
        result,
        constraints=_constraints("40", "50", "25", "25"),
        context=_context("100000.07"),
        universe=SMALL_UNIVERSE,
    )

    assert [a.ticker for a in out.allocations] == ["AAA", "BBB", "CASH"]
    assert [a.amount_pkr for a in out.allocations] == [
        Decimal("25000.01"),
        Decimal("12500.00"),
        Decimal("62500.06"),
    ]
    assert [a.weight_pct for a in out.allocations] == [
        Decimal("25.00"),
        Decimal("12.50"),
        Decimal("62.50"),
    ]
    assert [a.sector for a in out.allocations] == ["Cement", "Textile", None]
    assert sum(a.amount_pkr for a in out.allocations) == Decimal("100000.07")
    assert out.total_portfolio_value_pkr == Decimal("100000.07")
    assert out.status == "success"
    assert out.portfolio_mode == "new"
    assert out.metrics is None
    assert out.warnings == [METRICS_WARNING]
    assert out.holding_actions == []
    assert "AAA is 25.00% of the portfolio, part of the 25.00% given to Cement." in (
        out.allocations[0].rationale
    )
    assert out.allocations[2].rationale.startswith("CASH is 62.50% of the portfolio")
    assert [(e.sequence, e.step) for e in out.audit_trail] == [
        (1, "budget"),
        (2, "cash_remainder"),
        (3, "versions"),
    ]
    assert "allocation_test" in out.audit_trail[-1].explanation
    assert "test_v0" in out.audit_trail[-1].explanation
    assert all(e.actor == "quant" and e.timestamp == NOW for e in out.audit_trail)


def test_capital_with_fraction_of_a_paisa_rejected() -> None:
    result = _small_result({"AAA": 2500, "BBB": 1250, "CASH": 6250})
    with pytest.raises(PortfolioOutputError, match="fractions of a paisa"):
        _build(
            result,
            constraints=_constraints("40", "50", "25", "25"),
            context=_context("100.001"),
            universe=SMALL_UNIVERSE,
        )


# ------------------------------------------------------------- real universe


def test_real_universe_no_tie_break() -> None:
    result = _allocate()
    out = _build(result)

    # 45% in stocks: 18 psx_v1 stocks at 250 bp each, CASH 55%.
    stock_lines = [a for a in out.allocations if a.ticker != "CASH"]
    assert [a.ticker for a in stock_lines] == list(UNIVERSE.tickers())
    assert all(a.weight_pct == Decimal("2.50") for a in stock_lines)
    assert all(a.amount_pkr == Decimal("25000.00") for a in stock_lines)
    assert _line(out, "CASH").amount_pkr == Decimal("550000.00")
    assert out.allocations[-1].ticker == "CASH"
    sector_of = {e.ticker: e.sector for e in UNIVERSE.equities}
    assert all(a.sector == sector_of[a.ticker] for a in stock_lines)

    assert out.tie_breaker_triggered is False
    assert out.tie_breaker_reason is None
    assert out.unresolved_sectors_resolved == []
    assert out.winning_agent == "consensus"
    assert out.confidence_score == Decimal("0.62")
    assert out.debate_summary == "synthetic debate summary"
    assert out.source_citations == CITATIONS
    assert [e.step for e in out.audit_trail] == [
        "budget",
        "cash_remainder",
        "universe_note",
        "versions",
    ]
    assert "allocation_v1" in out.audit_trail[-1].explanation
    assert "psx_v1" in out.audit_trail[-1].explanation
    assert not any("tie-breaker" in a.rationale for a in out.allocations)


def test_tie_break_mixed_sides_with_overall() -> None:
    # Cement: Macro underweight vs Sector overweight -> Macro.
    # overall: Macro hold vs Sector reduce -> Sector.
    debate = _debate(
        overall="increase",
        unresolved=(
            ("Cement", "underweight", "0.6", "overweight", "0.9"),
            ("overall", "hold", "0.7", "reduce", "0.4"),
        ),
    )
    result = _allocate(debate=debate)
    out = _build(result, debate=debate)

    assert out.tie_breaker_triggered is True
    assert out.unresolved_sectors_resolved == ["Cement", "overall"]
    assert out.tie_breaker_reason == " ".join(tb.explanation for tb in result.tie_breaks)
    assert "Macro: underweight" in out.tie_breaker_reason
    assert out.winning_agent == "mixed"

    ties = [e for e in out.audit_trail if e.step == "tie_break"]
    assert [e.source_citation_ids for e in ties] == [["M1"], ["K1"]]
    assert [e.sequence for e in out.audit_trail] == list(range(1, len(out.audit_trail) + 1))
    assert all(e.source_citation_ids == [] for e in out.audit_trail if e.step != "tie_break")

    cement = _line(out, UNIVERSE.equities_in_sector("Cement")[0].ticker)
    assert "tie-breaker settled Cement with Macro's 'underweight'" in cement.rationale
    textile = _line(out, UNIVERSE.equities_in_sector("Textile")[0].ticker)
    assert "tie-breaker" not in textile.rationale
    assert "overall stock view to Sector's 'reduce'" in _line(out, "CASH").rationale


def test_tie_break_single_side_names_that_side() -> None:
    debate = _debate(unresolved=(("Cement", "underweight", "0.6", "overweight", "0.9"),))
    out = _build(_allocate(debate=debate), debate=debate)
    assert out.winning_agent == "macro"
    assert out.unresolved_sectors_resolved == ["Cement"]

    debate = _debate(unresolved=(("overall", "increase", "0.6", "hold", "0.9"),))
    out = _build(_allocate(debate=debate), debate=debate)
    assert out.winning_agent == "sector"
    assert out.unresolved_sectors_resolved == ["overall"]


def test_tie_break_without_matching_debate_proposition_rejected() -> None:
    debate = _debate(unresolved=(("Cement", "underweight", "0.6", "overweight", "0.9"),))
    with pytest.raises(PortfolioOutputError, match="no matching unresolved proposition"):
        _build(_allocate(debate=debate), debate=_debate())


def test_spill_marks_capped_sector() -> None:
    # Cement overweight at 1: 10.38% > 8% cap, excess spills to the others.
    constraints = _constraints(max_sector="8")
    result = _allocate(constraints, _debate({"Cement": ("overweight", "1")}))
    out = _build(result, constraints=constraints)

    assert result.spill_events == 1
    assert [e.step for e in out.audit_trail].count("spill") == 1
    for t in UNIVERSE.equities_in_sector("Cement"):
        assert "Cement was held at its sector cap" in _line(out, t.ticker).rationale
    for t in UNIVERSE.equities_in_sector("Textile"):
        assert "sector cap" not in _line(out, t.ticker).rationale
    assert "no sector could hold" not in _line(out, "CASH").rationale


def test_spill_to_cash_noted_on_cash_line() -> None:
    constraints = _constraints(max_sector="5")
    result = _allocate(constraints, _debate(overall="increase"))
    out = _build(result, constraints=constraints)

    assert [e.step for e in out.audit_trail].count("spill") == 6
    assert "money no sector could hold under its cap" in _line(out, "CASH").rationale


def test_within_sector_split_and_stock_cap_steps() -> None:
    constraints = _constraints(max_single="3")
    fractions = {
        s: {
            e.ticker: (Decimal(1) if i == 0 else Decimal(0))
            for i, e in enumerate(UNIVERSE.equities_in_sector(s))
        }
        for s in UNIVERSE.sectors()
    }
    result = allocate_new_portfolio(constraints, _debate(), UNIVERSE, AS_OF, PARAMS, fractions)
    steps = [e.step for e in _build(result, constraints=constraints).audit_trail]

    assert "within_sector_split" in steps
    assert steps.count("stock_cap") == 6


# ---------------------------------------------------------------- rejections


def test_rebalance_output_keeps_solver_conflicts_notes_and_actions() -> None:
    context = PortfolioBuildContext(
        as_of_date=AS_OF,
        portfolio_mode="rebalance",
        investable_capital_pkr=Decimal("10000"),
        existing_holdings=[
            PricedExistingHolding(
                ticker="LUCK",
                quantity=Decimal("1000"),
                current_price_pkr=Decimal("50"),
                price_source_citation_id="P1",
                must_keep=True,
            )
        ],
        source_citations=[
            SourceCitation(
                source_id="P1",
                source_name="synthetic price",
                retrieved_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            )
        ],
    )
    target = _allocate()
    solver = rebalance(
        _constraints(),
        target.weights_bp,
        [Holding("LUCK", 1000, 5000, must_keep=True)],
        1_000_000,
        UNIVERSE,
        AS_OF,
        {ticker: 5000 for ticker in UNIVERSE.tickers() if ticker != "LUCK"},
    )
    out = build_rebalance_portfolio_output(
        target,
        solver,
        _constraints(),
        _debate(),
        context,
        UNIVERSE,
        NOW,
        target_prices_paisa={"UBL": 5000},
    )
    assert out.portfolio_mode == "rebalance"
    assert out.holding_actions
    assert any("must_keep" in entry.explanation for entry in out.audit_trail)
    assert any("max_single_stock_pct" in entry.explanation for entry in out.audit_trail)
    assert any("P1" in entry.source_citation_ids for entry in out.audit_trail)
    target_price_entry = next(e for e in out.audit_trail if e.step == "target_prices")
    assert "UBL PKR 50.00" in target_price_entry.explanation


def test_rebalance_audit_carries_allocation_notes_tie_break_and_warnings() -> None:
    debate = _debate(
        unresolved=(
            ("Cement", "underweight", "0.6", "overweight", "0.9"),
        )
    ).model_copy(update={"warnings": ["synthetic debate warning"]})
    constraints = _constraints()
    target = _allocate(constraints, debate)
    context = PortfolioBuildContext(
        as_of_date=AS_OF,
        portfolio_mode="rebalance",
        investable_capital_pkr=Decimal("10000"),
        existing_holdings=[
            PricedExistingHolding(
                ticker="HBL",
                quantity=Decimal("10"),
                current_price_pkr=Decimal("50"),
                price_source_citation_id="P1",
            )
        ],
        source_citations=[*CITATIONS, SourceCitation(
            source_id="P1",
            source_name="synthetic price",
            retrieved_at=NOW,
        )],
    )
    solver = rebalance(
        constraints,
        target.weights_bp,
        [Holding("HBL", 10, 5000)],
        1_000_000,
        UNIVERSE,
        AS_OF,
        {ticker: 5000 for ticker in UNIVERSE.tickers() if ticker != "HBL"},
    )
    out = build_rebalance_portfolio_output(
        target, solver, constraints, debate, context, UNIVERSE, NOW,
        target_prices_paisa={ticker: 5000 for ticker in UNIVERSE.tickers() if ticker != "HBL"},
    )

    audit_text = [entry.explanation for entry in out.audit_trail]
    assert all(note in audit_text for note in target.audit_notes)
    tie = next(entry for entry in out.audit_trail if entry.step == "tie_break")
    assert tie.source_citation_ids == ["M1"]
    assert METRICS_WARNING in out.warnings
    assert "synthetic debate warning" in out.warnings


def test_ticker_not_in_universe_rejected() -> None:
    result = _small_result({"AAA": 2500, "ZZZ": 1250, "CASH": 6250})
    with pytest.raises(PortfolioOutputError, match="ZZZ"):
        _build(
            result,
            constraints=_constraints("40", "50", "25", "25"),
            universe=SMALL_UNIVERSE,
        )


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        _build(_allocate(), now=datetime(2026, 12, 3, 10, 0))


def test_date_mismatch_rejected() -> None:
    with pytest.raises(PortfolioOutputError, match="does not match"):
        _build(_allocate(), context=_context(as_of=date(2026, 12, 4)))


def test_universe_version_mismatch_rejected() -> None:
    with pytest.raises(PortfolioOutputError, match="universe"):
        _build(_allocate(), universe=replace(UNIVERSE, version="psx_v0"))


def test_unknown_audit_note_rejected() -> None:
    result = replace(_allocate(), audit_notes=_allocate().audit_notes + ("Something new.",))
    with pytest.raises(PortfolioOutputError, match="unrecognised audit note"):
        _build(result)


def test_schema_constraints_still_enforced() -> None:
    # A result breaking the investor's equity maximum is refused by the schema.
    result = _small_result({"AAA": 2500, "BBB": 2500, "CASH": 5000})
    with pytest.raises(ValidationError, match="Equity allocation exceeds"):
        _build(
            result,
            constraints=_constraints("40", "50", "25", "25"),
            universe=SMALL_UNIVERSE,
        )


# --------------------------------------------------------------- determinism


def test_same_input_same_output() -> None:
    debate = _debate(unresolved=(("Cement", "underweight", "0.6", "overweight", "0.9"),))
    result = _allocate(debate=debate)
    first = _build(result, debate=debate, context=_context("1234567.89"))
    second = _build(result, debate=debate, context=_context("1234567.89"))
    assert first == second
    assert first.model_dump_json() == second.model_dump_json()


# ------------------------------------------------------------ property test


def _pct(bp: int) -> Decimal:
    return Decimal(bp).scaleb(-2)


@st.composite
def scenarios(
    draw: st.DrawFn,
) -> tuple[RiskConstraints, DebateOutput, Universe, PortfolioBuildContext]:
    max_equity = draw(st.integers(0, 10000))
    min_liquidity = draw(st.integers(0, 10000 - max_equity))
    constraints = RiskConstraints(
        risk_level="moderate",
        max_equity_pct=_pct(max_equity),
        min_liquidity_pct=_pct(min_liquidity),
        max_single_stock_pct=_pct(draw(st.integers(0, max_equity))),
        max_sector_pct=_pct(draw(st.integers(0, max_equity))),
        time_horizon="medium",
    )
    confidence = st.integers(0, 100).map(lambda c: str(Decimal(c).scaleb(-2)))

    def side_pair(stances: tuple[str, ...]) -> tuple[str, str, str, str]:
        m, s = draw(st.lists(st.sampled_from(stances), min_size=2, max_size=2, unique=True))
        return m, draw(confidence), s, draw(confidence)

    sectors = {s: (draw(st.sampled_from(SECTOR_STANCES)), draw(confidence)) for s in SECTORS}
    unresolved: list[Unresolved] = [
        (s, *side_pair(SECTOR_STANCES)) for s in SECTORS if draw(st.booleans())
    ]
    if draw(st.booleans()):
        unresolved.append(("overall", *side_pair(OVERALL_STANCES)))
    debate = _debate(sectors, draw(st.sampled_from(OVERALL_STANCES)), tuple(unresolved))

    unlisted = draw(st.sets(st.sampled_from(UNIVERSE.tickers())))
    universe = replace(
        UNIVERSE,
        equities=tuple(
            replace(e, listed_from=date(2030, 1, 1)) if e.ticker in unlisted else e
            for e in UNIVERSE.equities
        ),
    )
    paisa = draw(st.integers(1, 10**14))
    context = _context(str(Decimal(paisa).scaleb(-2)))
    return constraints, debate, universe, context


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_output_always_valid_and_sums_exactly(
    scenario: tuple[RiskConstraints, DebateOutput, Universe, PortfolioBuildContext],
) -> None:
    constraints, debate, universe, context = scenario
    result = allocate_new_portfolio(constraints, debate, universe, AS_OF, PARAMS)
    out = build_new_portfolio_output(result, constraints, debate, context, universe, NOW)

    # Round-trips through full validation.
    assert PortfolioConstructorOutput.model_validate(out.model_dump()) == out
    assert sum(a.amount_pkr for a in out.allocations) == context.investable_capital_pkr
    assert sum(a.weight_pct for a in out.allocations) == Decimal(100)
    assert all(a.weight_pct > 0 for a in out.allocations if a.ticker != "CASH")
    assert [a.ticker for a in out.allocations].count("CASH") == 1
    assert out.tie_breaker_triggered == bool(debate.unresolved)
    assert out.unresolved_sectors_resolved == [u.topic for u in debate.unresolved]
    assert [e.sequence for e in out.audit_trail] == list(range(1, len(out.audit_trail) + 1))
    assert build_new_portfolio_output(result, constraints, debate, context, universe, NOW) == out
