from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.allocation import (  # noqa: E402  (needs the sys.path line above)
    AllocationError,
    allocate_new_portfolio,
    tie_break,
)
from app.quant.params import load_allocation_params  # noqa: E402
from app.quant.universe import Universe, load_universe  # noqa: E402
from app.schemas.common import SourceCitation  # noqa: E402
from app.schemas.debate import (  # noqa: E402
    DebateArgument,
    DebateOutput,
    SidePosition,
    UnresolvedProposition,
)
from app.schemas.market_view import MarketView, OverallStockView, SectorMarketView  # noqa: E402
from app.schemas.risk_profiler import RiskConstraints  # noqa: E402

AS_OF = date(2026, 12, 3)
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
UNIVERSE = load_universe()
CITATION = SourceCitation(
    source_id="S1",
    source_name="synthetic test source",
    retrieved_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
)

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
    """``sectors`` maps sector -> (stance, confidence) in market_view; others neutral 0.5.

    For an unresolved topic, the market_view entry is the placeholder."""
    sectors = sectors or {}
    return DebateOutput(
        status="success",
        as_of_date=AS_OF,
        debate_summary="synthetic debate",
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
                view=overall,
                confidence_score=Decimal("0.5"),
                source_citation_ids=["S1"],
            ),
        ),
        winning_agent="mixed" if unresolved else "consensus",
        unresolved_sectors=[u[0] for u in unresolved if u[0] != "overall"],
        unresolved=[
            UnresolvedProposition(
                topic=topic,
                macro=SidePosition(
                    stance=m_stance,
                    confidence_score=Decimal(m_conf),
                    source_citation_ids=["S1"],
                ),
                sector=SidePosition(
                    stance=s_stance,
                    confidence_score=Decimal(s_conf),
                    source_citation_ids=["S1"],
                ),
            )
            for topic, m_stance, m_conf, s_stance, s_conf in unresolved
        ],
        confidence_score=Decimal("0.5"),
        source_citations=[CITATION],
    )


def _run(
    constraints: RiskConstraints | None = None,
    debate: DebateOutput | None = None,
    universe: Universe = UNIVERSE,
):
    return allocate_new_portfolio(
        constraints or _constraints(), debate or _debate(), universe, AS_OF, PARAMS
    )


def _tickers(sector: str, universe: Universe = UNIVERSE) -> list[str]:
    return [e.ticker for e in universe.equities_in_sector(sector)]


def _sector_bp(weights: dict[str, int], universe: Universe = UNIVERSE) -> dict[str, int]:
    out = {s: 0 for s in universe.sectors()}
    sector_of = {e.ticker: e.sector for e in universe.equities}
    for ticker, bp in weights.items():
        if ticker != "CASH":
            out[sector_of[ticker]] += bp
    return out


# --------------------------------------------------------------- hand examples


def test_hand_calculated_neutral_hold() -> None:
    # ceiling min(60, 100-20) = 60; hold uses 0.75 -> 45% in stocks;
    # 6 sectors -> 7.5% each; 3 stocks each -> 2.5% = 250 bp; CASH 55%.
    result = _run()

    assert set(result.weights_bp) == set(UNIVERSE.tickers()) | {"CASH"}
    assert all(result.weights_bp[t] == 250 for t in UNIVERSE.tickers())
    assert set(_sector_bp(result.weights_bp).values()) == {750}
    assert result.weights_bp["CASH"] == 5500
    assert sum(result.weights_bp.values()) == 10000
    assert result.spill_events == 0
    assert result.tie_breaks == ()
    assert result.params_version == "allocation_v1"
    assert result.universe_version == "psx_v1"


def test_overweight_and_underweight_move_sectors_the_right_way() -> None:
    # factors: Cement 1 + 0.5*0.8 = 1.4, Textile 1 - 0.5*0.6 = 0.7, others 1;
    # sum 6.1. Cement 45*1.4/6.1/3 = 3.4426% -> 344 bp, Textile
    # 45*0.7/6.1/3 = 1.7213% -> 172 bp, neutral 45/6.1/3 = 2.4590% -> 245 bp.
    result = _run(debate=_debate({"Cement": ("overweight", "0.8"), "Textile": ("underweight", "0.6")}))
    w = result.weights_bp

    assert {w[t] for t in _tickers("Cement")} == {344}
    assert {w[t] for t in _tickers("Textile")} == {172}
    assert {w[t] for t in _tickers("Fertilizer")} == {245}
    sector = _sector_bp(w)
    assert sector["Cement"] > 750 > sector["Textile"]
    # the sector values sum to the 45% budget; flooring 18 stocks loses < 18 bp
    equity = 10000 - w["CASH"]
    assert equity == 4488
    assert 4500 - 18 < equity <= 4500


def test_cap_overflow_goes_to_sectors_with_room() -> None:
    # Cement overweight at confidence 1: 45*1.5/6.5 = 10.3846% > 8% cap.
    # Excess 2.3846% splits equally over the 5 equal sectors: 6.9231 + 0.4769 = 7.4%.
    result = _run(
        constraints=_constraints(max_sector="8"),
        debate=_debate({"Cement": ("overweight", "1")}),
    )
    w = result.weights_bp

    assert {w[t] for t in _tickers("Cement")} == {266}  # 8 / 3 = 2.6667%
    assert {w[t] for t in _tickers("Textile")} == {246}  # 7.4 / 3 = 2.4667%
    assert result.spill_events == 1
    assert any("Cement was above its cap of 8%" in n for n in result.audit_notes)
    assert all(bp <= 800 for bp in _sector_bp(w).values())


def test_when_every_sector_is_full_the_rest_stays_in_cash() -> None:
    # increase -> budget 60%; 10% per sector but cap 5% -> 30% to CASH.
    result = _run(
        constraints=_constraints(max_sector="5"),
        debate=_debate(overall="increase"),
    )
    w = result.weights_bp

    assert all(w[t] == 166 for t in UNIVERSE.tickers())  # 5 / 3 = 1.6667%
    assert w["CASH"] == 10000 - 18 * 166
    assert result.spill_events == 6
    assert any("moved to CASH, because every sector was full" in n for n in result.audit_notes)


# ---------------------------------------------------------------- tie-breaker


def test_unresolved_sector_takes_the_lower_exposure_side_and_ignores_placeholder() -> None:
    # Placeholder says overweight at 1.0; the tie-breaker must use Macro's
    # underweight at 0.6 instead: factor 0.7, sum 5.7.
    debate = _debate(
        {"Cement": ("overweight", "1")},
        unresolved=(("Cement", "underweight", "0.6", "overweight", "0.9"),),
    )
    result = _run(debate=debate)
    w = result.weights_bp

    (tb,) = result.tie_breaks
    assert (tb.topic, tb.chosen_side, tb.chosen_stance, tb.confidence_score) == (
        "Cement",
        "macro",
        "underweight",
        Decimal("0.6"),
    )
    assert (tb.macro_stance, tb.sector_stance) == ("underweight", "overweight")
    assert tb.explanation in result.audit_notes
    assert {w[t] for t in _tickers("Cement")} == {184}  # 45*0.7/5.7/3 = 1.8421%
    assert {w[t] for t in _tickers("Textile")} == {263}  # 45/5.7/3 = 2.6316%
    # identical to a debate that resolved Cement as underweight at 0.6
    resolved = _run(debate=_debate({"Cement": ("underweight", "0.6")}))
    assert resolved.weights_bp == w


def test_unresolved_sector_can_pick_the_sector_side() -> None:
    debate = _debate(unresolved=(("Cement", "overweight", "0.9", "neutral", "0.3"),))
    (tb,) = _run(debate=debate).tie_breaks

    assert (tb.chosen_side, tb.chosen_stance, tb.confidence_score) == (
        "sector",
        "neutral",
        Decimal("0.3"),
    )


def test_unresolved_overall_takes_the_lower_of_hold_and_reduce() -> None:
    # Placeholder says increase (budget 60%); the tie-breaker must take reduce (30%).
    debate = _debate(overall="increase", unresolved=(("overall", "hold", "0.7", "reduce", "0.4"),))
    result = _run(debate=debate)

    (tb,) = result.tie_breaks
    assert (tb.topic, tb.chosen_side, tb.chosen_stance) == ("overall", "sector", "reduce")
    assert all(result.weights_bp[t] == 166 for t in UNIVERSE.tickers())  # 30/6/3 = 1.6667%
    assert 10000 - result.weights_bp["CASH"] <= 3000

    flipped = _debate(overall="increase", unresolved=(("overall", "reduce", "0.4", "hold", "0.7"),))
    (tb,) = _run(debate=flipped).tie_breaks
    assert (tb.chosen_side, tb.chosen_stance) == ("macro", "reduce")


def test_equal_exposure_cannot_be_tie_broken() -> None:
    # The schema forbids equal stances; build one without validation.
    side = SidePosition.model_construct(
        stance="neutral", confidence_score=Decimal("0.5"), source_citation_ids=["S1"]
    )
    item = UnresolvedProposition.model_construct(topic="Cement", macro=side, sector=side)

    with pytest.raises(AllocationError, match="same exposure"):
        tie_break(item)


# --------------------------------------------------------------- eligibility


def _with_cement_listed_from(listed_from: date) -> Universe:
    return replace(
        UNIVERSE,
        equities=tuple(
            replace(e, listed_from=listed_from) if e.sector == "Cement" else e
            for e in UNIVERSE.equities
        ),
    )


def test_sector_with_no_eligible_stock_gets_zero() -> None:
    universe = _with_cement_listed_from(date(2030, 1, 1))
    result = _run(universe=universe)
    w = result.weights_bp

    assert not set(_tickers("Cement", universe)) & set(w)
    assert _sector_bp(w, universe)["Cement"] == 0
    # its 7.5% spills equally to the other five: 9% each, 3% per stock
    assert all(w[t] == 300 for t in w if t != "CASH")
    assert w["CASH"] == 5500
    assert result.spill_events == 1
    assert any("Cement has no eligible stock on 2026-12-03" in n for n in result.audit_notes)


def test_null_restriction_note_appears_once() -> None:
    notes = _run().audit_notes
    assert sum("lot rounding skipped" in n for n in notes) == 1

    filled = replace(
        UNIVERSE,
        equities=tuple(
            replace(e, board_lot=500, listed_from=date(2000, 1, 1), listed_to=date(2100, 1, 1))
            for e in UNIVERSE.equities
        ),
    )
    assert not any("lot rounding skipped" in n for n in _run(universe=filled).audit_notes)


# ------------------------------------------------------------ property tests


def _pct(bp: int) -> Decimal:
    return Decimal(bp).scaleb(-2)


@st.composite
def scenarios(draw: st.DrawFn) -> tuple[RiskConstraints, DebateOutput, Universe]:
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
    return constraints, debate, universe


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_allocation_properties(scenario: tuple[RiskConstraints, DebateOutput, Universe]) -> None:
    constraints, debate, universe = scenario
    result = allocate_new_portfolio(constraints, debate, universe, AS_OF, PARAMS)
    w = result.weights_bp

    assert all(isinstance(bp, int) and bp >= 0 for bp in w.values())
    assert sum(w.values()) == 10000
    assert set(w) - {"CASH"} <= {e.ticker for e in universe.eligible_at(AS_OF)}
    assert _pct(10000 - w["CASH"]) <= constraints.max_equity_pct
    assert _pct(w["CASH"]) >= constraints.min_liquidity_pct
    assert all(_pct(bp) <= constraints.max_single_stock_pct for t, bp in w.items() if t != "CASH")
    assert all(_pct(bp) <= constraints.max_sector_pct for bp in _sector_bp(w, universe).values())
    assert allocate_new_portfolio(constraints, debate, universe, AS_OF, PARAMS) == result
