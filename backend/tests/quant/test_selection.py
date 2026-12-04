from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant import selection  # noqa: E402  (needs the sys.path line above)
from app.quant.allocation import AllocationError, allocate_new_portfolio  # noqa: E402
from app.quant.metrics import MetricsError, PriceSeries, annualised_volatility  # noqa: E402
from app.quant.params import ParamsError, load_allocation_params, load_metrics_params  # noqa: E402
from app.quant.selection import (  # noqa: E402
    SelectionError,
    inverse_volatility_weights,
    normalise,
    universe_sector_weights,
    within_sector_weights,
)
from app.quant.selection_params import load_selection_params  # noqa: E402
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
START = date(2026, 6, 1)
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
METRICS = load_metrics_params()
SELECTION = load_selection_params()
UNIVERSE = load_universe()
CEMENT = UNIVERSE.equities_in_sector("Cement")
CITATION = SourceCitation(
    source_id="S1",
    source_name="synthetic test source",
    retrieved_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
)

Unresolved = tuple[str, str, str, str, str]


# ------------------------------------------------------------------- helpers


def _series(closes: list[int | str | Decimal], start: date = START) -> PriceSeries:
    """Synthetic prices, one per calendar day from ``start``."""
    return tuple((start + timedelta(days=i), Decimal(str(c))) for i, c in enumerate(closes))


def _zigzag(prices: int, low: int, high: int) -> PriceSeries:
    """Alternating closes: wider swings give higher volatility."""
    return _series([low if i % 2 == 0 else high for i in range(prices)])


def _cement_prices(prices: int = 61) -> dict[str, PriceSeries]:
    swings = (101, 103, 107)
    return {e.ticker: _zigzag(prices, 100, h) for e, h in zip(CEMENT, swings)}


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


def _tickers(sector: str, universe: Universe = UNIVERSE) -> list[str]:
    return [e.ticker for e in universe.equities_in_sector(sector)]


def _sector_bp(weights: dict[str, int], universe: Universe = UNIVERSE) -> dict[str, int]:
    out = {s: 0 for s in universe.sectors()}
    sector_of = {e.ticker: e.sector for e in universe.equities}
    for ticker, bp in weights.items():
        if ticker != "CASH":
            out[sector_of[ticker]] += bp
    return out


def _fractions(cement: tuple[str, str, str]) -> dict[str, dict[str, Decimal]]:
    """Cement gets ``cement`` (in universe order); every other sector 0.4/0.3/0.3."""
    out: dict[str, dict[str, Decimal]] = {}
    for s in SECTORS:
        values = cement if s == "Cement" else ("0.4", "0.3", "0.3")
        out[s] = {t: Decimal(v) for t, v in zip(_tickers(s), values)}
    return out


def _pct(bp: int) -> Decimal:
    return Decimal(bp).scaleb(-2)


# ------------------------------------------------------------------ params


def test_committed_selection_params_load() -> None:
    assert SELECTION.version == "selection_v1"
    assert SELECTION.source == "v1 default, author judgment"
    assert SELECTION.min_returns == 60


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("version: t\nsource: t\nmin_returns: 1\n", "at least 2"),
        ("version: t\nsource: t\nmin_returns: 6.5\n", "positive integer"),
        ("version: t\nsource: t\nmin_returns: 60\nextra: 1\n", "keys must be exactly"),
        ("version: ''\nsource: t\nmin_returns: 60\n", "non-empty"),
    ],
)
def test_invalid_selection_params_raise(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "selection.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ParamsError, match=message):
        load_selection_params(path)


# ------------------------------------------------------------ hand examples


def test_inverse_volatility_hand_example() -> None:
    # 1/0.1 = 10, 1/0.2 = 5, 1/0.2 = 5; sum 20 -> 0.5, 0.25, 0.25.
    weights = inverse_volatility_weights(
        {"A": Decimal("0.10"), "B": Decimal("0.20"), "C": Decimal("0.20")}
    )
    assert weights == {"A": Decimal("0.5"), "B": Decimal("0.25"), "C": Decimal("0.25")}


def test_within_sector_hand_example_uses_metrics_volatility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prices = _cement_prices()
    vol_by_series = {
        prices[CEMENT[0].ticker]: Decimal("0.10"),
        prices[CEMENT[1].ticker]: Decimal("0.20"),
        prices[CEMENT[2].ticker]: Decimal("0.20"),
    }
    monkeypatch.setattr(
        selection, "annualised_volatility", lambda series, as_of, params: vol_by_series[series]
    )

    weights, notes = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    assert list(weights.values()) == [Decimal("0.5"), Decimal("0.25"), Decimal("0.25")]
    (note,) = notes
    assert "inverse annualised volatility" in note
    assert f"{CEMENT[0].ticker} 50%" in note


def test_real_volatility_gives_lower_vol_more_weight() -> None:
    prices = _cement_prices()
    weights, _ = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)
    vols = {e.ticker: annualised_volatility(prices[e.ticker], AS_OF, METRICS) for e in CEMENT}

    assert weights == inverse_volatility_weights(vols)
    w = list(weights.values())
    assert w[0] > w[1] > w[2] > 0
    assert sum(w) == 1


def test_default_params_are_the_committed_file() -> None:
    prices = _cement_prices()
    assert within_sector_weights(CEMENT, prices, AS_OF, METRICS) == within_sector_weights(
        CEMENT, prices, AS_OF, METRICS, SELECTION
    )


# ----------------------------------------------------------------- fallback

EQUAL_THIRDS = [Decimal("0.333333333334"), Decimal("0.333333333333"), Decimal("0.333333333333")]


def test_exactly_min_returns_is_enough() -> None:
    _, notes = within_sector_weights(CEMENT, _cement_prices(61), AS_OF, METRICS, SELECTION)
    assert "inverse annualised volatility" in notes[0]


def test_short_series_gives_equal_weights_and_names_the_stock() -> None:
    prices = _cement_prices()
    short = CEMENT[1].ticker
    prices[short] = _zigzag(60, 100, 103)  # 59 returns

    weights, notes = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    assert list(weights.values()) == EQUAL_THIRDS
    assert sum(weights.values()) == 1
    (note,) = notes
    assert note.startswith("Cement: equal weights")
    assert f"{short} has only 59 daily returns (60 needed)" in note


def test_missing_and_zero_volatility_give_equal_weights() -> None:
    prices = _cement_prices()
    missing, flat = CEMENT[0].ticker, CEMENT[2].ticker
    del prices[missing]
    prices[flat] = _series([100] * 61)

    weights, notes = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    assert list(weights.values()) == EQUAL_THIRDS
    (note,) = notes
    assert f"{missing} has no price series" in note
    assert f"{flat} has zero volatility" in note


def test_one_price_and_empty_series_count_as_zero_returns() -> None:
    prices = _cement_prices()
    prices[CEMENT[0].ticker] = _series([100])
    prices[CEMENT[1].ticker] = ()

    weights, notes = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    assert list(weights.values()) == EQUAL_THIRDS
    assert notes[0].count("has only 0 daily returns") == 2


# -------------------------------------------------------- refused inputs


def test_lookahead_series_is_an_error_not_a_fallback() -> None:
    prices = _cement_prices()
    prices[CEMENT[0].ticker] = _series(list(range(100, 161)), start=AS_OF - timedelta(days=10))
    with pytest.raises(MetricsError, match="lookahead"):
        within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    prices[CEMENT[0].ticker] = _series([100], start=AS_OF + timedelta(days=1))
    with pytest.raises(SelectionError, match="lookahead"):
        within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)


def test_ineligible_empty_or_mixed_input_raises() -> None:
    prices = _cement_prices()
    late = replace(CEMENT[0], listed_from=date(2030, 1, 1))
    with pytest.raises(SelectionError, match="not eligible"):
        within_sector_weights((late, *CEMENT[1:]), prices, AS_OF, METRICS, SELECTION)
    with pytest.raises(SelectionError, match="at least one"):
        within_sector_weights((), prices, AS_OF, METRICS, SELECTION)
    bank = UNIVERSE.equities_in_sector("Commercial Banks")[0]
    with pytest.raises(SelectionError, match="more than one sector"):
        within_sector_weights((*CEMENT, bank), prices, AS_OF, METRICS, SELECTION)


# ---------------------------------------------------------------- exact sum


@st.composite
def sector_prices(draw: st.DrawFn) -> dict[str, PriceSeries]:
    out: dict[str, PriceSeries] = {}
    for equity in CEMENT:
        if draw(st.integers(0, 9)) == 0:
            continue  # missing series
        length = draw(st.integers(55, 75))
        closes = draw(st.lists(st.integers(1, 2000), min_size=length, max_size=length))
        out[equity.ticker] = _series([Decimal(c).scaleb(-1) for c in closes])
    return out


@settings(max_examples=60, deadline=None)
@given(sector_prices())
def test_weights_sum_to_exactly_one(prices: dict[str, PriceSeries]) -> None:
    weights, notes = within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION)

    assert list(weights) == [e.ticker for e in CEMENT]
    assert all(w > 0 for w in weights.values())
    assert sum(weights.values()) == 1  # default Decimal context, not the 50-digit one
    assert all(w == w.quantize(Decimal("1e-12")) for w in weights.values())
    assert len(notes) == 1
    assert within_sector_weights(CEMENT, prices, AS_OF, METRICS, SELECTION) == (weights, notes)


def test_universe_sector_weights_skips_sectors_without_eligible_stocks() -> None:
    prices = {e.ticker: _zigzag(61, 100, 105) for e in UNIVERSE.equities}
    universe = replace(
        UNIVERSE,
        equities=tuple(
            replace(e, listed_from=date(2030, 1, 1)) if e.sector == "Cement" else e
            for e in UNIVERSE.equities
        ),
    )

    weights, notes = universe_sector_weights(universe, prices, AS_OF, METRICS, SELECTION)

    assert list(weights) == [s for s in SECTORS if s != "Cement"]
    assert all(sum(w.values()) == 1 for w in weights.values())
    assert len(notes) == 5
    # feeds straight into allocation
    result = allocate_new_portfolio(
        _constraints(), _debate(), universe, AS_OF, PARAMS, within_sector_weights=weights
    )
    assert sum(result.weights_bp.values()) == 10000


# --------------------------------------------------- allocation integration


def test_allocation_splits_by_within_sector_weights() -> None:
    # Neutral hold: 7.5% per sector. Cement 0.5/0.25/0.25 -> 3.75/1.875/1.875%.
    result = allocate_new_portfolio(
        _constraints(),
        _debate(),
        UNIVERSE,
        AS_OF,
        PARAMS,
        within_sector_weights=_fractions(("0.5", "0.25", "0.25")),
    )
    w = result.weights_bp

    assert [w[t] for t in _tickers("Cement")] == [375, 187, 187]
    assert [w[t] for t in _tickers("Textile")] == [300, 225, 225]
    assert sum(w.values()) == 10000
    assert w["CASH"] == 10000 - sum(bp for t, bp in w.items() if t != "CASH")
    assert any("supplied within-sector weights" in n for n in result.audit_notes)
    assert not any("single-stock cap" in n for n in result.audit_notes)


def test_stock_cap_overflow_goes_to_the_sectors_other_stocks() -> None:
    # Cap 3%: Cement 7.5% x 0.8/0.1/0.1 = 6/0.75/0.75. First stock cut to 3%;
    # the 3% excess splits 1:1 over the other two -> 2.25% each.
    result = allocate_new_portfolio(
        _constraints(max_single="3"),
        _debate(),
        UNIVERSE,
        AS_OF,
        PARAMS,
        within_sector_weights=_fractions(("0.8", "0.1", "0.1")),
    )
    w = result.weights_bp
    first = _tickers("Cement")[0]

    assert [w[t] for t in _tickers("Cement")] == [300, 225, 225]
    assert _sector_bp(w)["Cement"] == 750
    assert all(bp <= 300 for t, bp in w.items() if t != "CASH")
    assert sum(w.values()) == 10000
    assert any(
        f"In Cement, {first} was above the 3% single-stock cap; 3% moved" in n
        for n in result.audit_notes
    )


def test_stock_cap_overflow_repeats_until_none_is_over() -> None:
    # 7.5% x 0.9/0.09/0.01 = 6.75/0.675/0.075. Cut the first to 3%; its 3.75%
    # excess splits 9:1 -> 4.05/0.45; the second is now over, cut to 3%, and
    # its 1.05% goes to the third -> 3/3/1.5.
    result = allocate_new_portfolio(
        _constraints(max_single="3"),
        _debate(),
        UNIVERSE,
        AS_OF,
        PARAMS,
        within_sector_weights=_fractions(("0.9", "0.09", "0.01")),
    )
    w = result.weights_bp
    a, b, _ = _tickers("Cement")

    assert [w[t] for t in _tickers("Cement")] == [300, 300, 150]
    assert any(f"In Cement, {a}, {b} were above" in n for n in result.audit_notes)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda f: f.pop("Cement"), "no within-sector weights for Cement"),
        (lambda f: f["Cement"].popitem(), "exactly the eligible stocks"),
        (lambda f: f.__setitem__("Nowhere", {}), "not in the universe"),
        (
            lambda f: f["Cement"].__setitem__(_tickers("Cement")[0], Decimal("0.6")),
            "sum to exactly 1",
        ),
        (
            lambda f: f["Cement"].__setitem__(_tickers("Cement")[0], Decimal("-0.1")),
            ">= 0",
        ),
    ],
)
def test_bad_within_sector_weights_raise(mutate, message: str) -> None:  # type: ignore[no-untyped-def]
    fractions = _fractions(("0.5", "0.25", "0.25"))
    mutate(fractions)
    with pytest.raises(AllocationError, match=message):
        allocate_new_portfolio(
            _constraints(), _debate(), UNIVERSE, AS_OF, PARAMS, within_sector_weights=fractions
        )


def test_none_gives_the_old_equal_split_result() -> None:
    old = allocate_new_portfolio(_constraints(), _debate(), UNIVERSE, AS_OF, PARAMS)
    explicit = allocate_new_portfolio(
        _constraints(), _debate(), UNIVERSE, AS_OF, PARAMS, within_sector_weights=None
    )

    assert explicit == old
    # the equal-split numbers from test_allocation.test_hand_calculated_neutral_hold
    assert all(old.weights_bp[t] == 250 for t in UNIVERSE.tickers())
    assert old.weights_bp["CASH"] == 5500
    assert not any("within-sector" in n for n in old.audit_notes)


# ---------------------------------------------------------- property tests


@st.composite
def scenarios(
    draw: st.DrawFn,
) -> tuple[RiskConstraints, DebateOutput, Universe, dict[str, dict[str, Decimal]]]:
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
    eligible = universe.eligible_at(AS_OF)
    fractions: dict[str, dict[str, Decimal]] = {}
    for s in SECTORS:
        tickers = [e.ticker for e in eligible if e.sector == s]
        if tickers:
            raw = {t: Decimal(draw(st.integers(0, 1000))) for t in tickers}
            fractions[s] = normalise(raw)
    return constraints, debate, universe, fractions


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_allocation_properties_with_random_within_sector_weights(
    scenario: tuple[RiskConstraints, DebateOutput, Universe, dict[str, dict[str, Decimal]]],
) -> None:
    constraints, debate, universe, fractions = scenario
    result = allocate_new_portfolio(
        constraints, debate, universe, AS_OF, PARAMS, within_sector_weights=fractions
    )
    w = result.weights_bp

    assert all(isinstance(bp, int) and bp >= 0 for bp in w.values())
    assert sum(w.values()) == 10000
    assert set(w) - {"CASH"} <= {e.ticker for e in universe.eligible_at(AS_OF)}
    assert _pct(10000 - w["CASH"]) <= constraints.max_equity_pct
    assert _pct(w["CASH"]) >= constraints.min_liquidity_pct
    assert all(_pct(bp) <= constraints.max_single_stock_pct for t, bp in w.items() if t != "CASH")
    assert all(_pct(bp) <= constraints.max_sector_pct for bp in _sector_bp(w, universe).values())
    assert (
        allocate_new_portfolio(
            constraints, debate, universe, AS_OF, PARAMS, within_sector_weights=fractions
        )
        == result
    )
    # The sector totals match the equal-split run except for flooring each stock.
    equal = allocate_new_portfolio(constraints, debate, universe, AS_OF, PARAMS)
    assert allocate_new_portfolio(
        constraints, debate, universe, AS_OF, PARAMS, within_sector_weights=None
    ) == equal
    eq_sector, new_sector = _sector_bp(equal.weights_bp, universe), _sector_bp(w, universe)
    for s in SECTORS:
        n = len([e for e in universe.eligible_at(AS_OF) if e.sector == s])
        assert abs(eq_sector[s] - new_sector[s]) < max(n, 1)
