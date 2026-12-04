from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.board_lots import NULL_LOT_NOTE  # noqa: E402  (needs the sys.path line above)
from app.quant.constraint_solver import (  # noqa: E402
    Holding,
    RebalanceResult,
    SolverError,
    rebalance,
)
from app.quant.universe import CashEntry, Equity, Universe, load_universe  # noqa: E402
from app.schemas.portfolio import PortfolioConstructorOutput  # noqa: E402
from app.schemas.risk_profiler import RiskConstraints  # noqa: E402

AS_OF = date(2026, 12, 3)
UNIVERSE = load_universe()
TOTAL = 100_000_000  # PKR 1,000,000.00 in paisa
SECTORS = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)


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


def _targets(**stocks: int) -> dict[str, int]:
    weights = dict(stocks)
    weights["CASH"] = 10000 - sum(stocks.values())
    return weights


def _equity(
    ticker: str,
    sector: str,
    board_lot: int | None = None,
    listed_to: date | None = None,
) -> Equity:
    return Equity(
        ticker=ticker,
        name=f"{ticker} synthetic",
        sector=sector,
        board_lot=board_lot,
        listed_from=None,
        listed_to=listed_to,
        data_available=True,
    )


def _universe(*equities: Equity) -> Universe:
    return Universe(version="synthetic", equities=tuple(equities), cash=CashEntry("CASH"))


def _to_output(result: RebalanceResult, constraints: RiskConstraints, universe: Universe) -> PortfolioConstructorOutput:
    """The result must fit the output schema, which rejects any cap break."""
    sector_of = {e.ticker: e.sector for e in universe.equities}
    return PortfolioConstructorOutput(
        status="success",
        as_of_date=AS_OF,
        portfolio_mode="rebalance",
        total_portfolio_value_pkr=Decimal(result.total_paisa) / 100,
        allocations=[
            {
                "ticker": ticker,
                "sector": None if ticker == "CASH" else sector_of[ticker],
                "weight_pct": Decimal(bp) / 100,
                "amount_pkr": Decimal(result.amounts_paisa[ticker]) / 100,
                "rationale": "synthetic",
            }
            for ticker, bp in result.weights_bp.items()
        ],
        constraints_applied=constraints,
        debate_summary="synthetic",
        winning_agent="consensus",
        tie_breaker_triggered=False,
        confidence_score=Decimal("0.5"),
        audit_trail=[
            {
                "sequence": 1,
                "timestamp": datetime(2026, 12, 3, tzinfo=timezone.utc),
                "actor": "quant",
                "step": "rebalance",
                "explanation": "synthetic",
            }
        ],
    )


def _assert_totals(result: RebalanceResult) -> None:
    assert sum(result.weights_bp.values()) == 10000
    assert sum(result.amounts_paisa.values()) == result.total_paisa
    assert result.weights_bp.keys() == result.amounts_paisa.keys()


# --- hand example ----------------------------------------------------------


def test_hand_example_new_money() -> None:
    constraints = _constraints()
    result = rebalance(
        constraints, _targets(LUCK=500), [], TOTAL, UNIVERSE, AS_OF, {"LUCK": 10_000}
    )
    assert result.total_paisa == TOTAL
    assert result.final_quantities == {"LUCK": 500}
    assert result.amounts_paisa == {"LUCK": 5_000_000, "CASH": 95_000_000}
    assert result.weights_bp == {"LUCK": 500, "CASH": 9500}
    assert result.actions == {"LUCK": "buy"}
    assert result.conflicts == ()
    assert result.solver_used is False
    assert NULL_LOT_NOTE in result.notes
    _to_output(result, constraints, UNIVERSE)


# --- must_keep --------------------------------------------------------------


def test_must_keep_above_target_is_raised_to_current_value() -> None:
    holding = Holding("LUCK", 1000, 10_000, must_keep=True)  # PKR 100,000.00 = 10%
    result = rebalance(
        _constraints(), _targets(LUCK=500), [holding], TOTAL - 10_000_000, UNIVERSE, AS_OF, {}
    )
    assert result.final_quantities["LUCK"] == 1000
    assert result.actions["LUCK"] == "hold"
    assert result.weights_bp["LUCK"] == 1000
    assert result.conflicts == ()
    assert result.solver_used is True
    assert any("LUCK is must_keep" in note for note in result.notes)


def test_non_must_keep_is_reduced_to_target() -> None:
    holding = Holding("LUCK", 1000, 10_000)
    result = rebalance(
        _constraints(), _targets(LUCK=500), [holding], TOTAL - 10_000_000, UNIVERSE, AS_OF, {}
    )
    assert result.final_quantities["LUCK"] == 500
    assert result.actions["LUCK"] == "reduce"
    assert result.amounts_paisa["LUCK"] == 5_000_000
    assert result.solver_used is False


def test_held_ticker_missing_from_target_is_sold() -> None:
    holding = Holding("LUCK", 1000, 10_000)
    result = rebalance(
        _constraints(), _targets(), [holding], TOTAL - 10_000_000, UNIVERSE, AS_OF, {}
    )
    assert result.final_quantities["LUCK"] == 0
    assert result.actions["LUCK"] == "sell"
    assert result.weights_bp == {"CASH": 10000}


def test_must_keep_above_single_cap_is_cut_with_conflict() -> None:
    constraints = _constraints()
    holding = Holding("LUCK", 2000, 10_000, must_keep=True)  # 20% of total, cap 10%
    result = rebalance(
        constraints, _targets(LUCK=500), [holding], TOTAL - 20_000_000, UNIVERSE, AS_OF, {}
    )
    assert result.weights_bp["LUCK"] == 1000
    assert result.final_quantities["LUCK"] == 1000
    assert result.actions["LUCK"] == "reduce"
    (conflict,) = result.conflicts
    assert conflict.ticker == "LUCK"
    assert conflict.cap == "max_single_stock_pct"
    assert conflict.current_value_paisa == 20_000_000
    assert conflict.allowed_value_paisa == 10_000_000
    assert "must_keep" in conflict.explanation
    _to_output(result, constraints, UNIVERSE)


def test_sector_cut_takes_from_non_must_keep_first() -> None:
    constraints = _constraints(max_single="15")
    holding = Holding("LUCK", 1500, 10_000, must_keep=True)  # 15%, Cement cap 20%
    result = rebalance(
        constraints,
        _targets(LUCK=500, DGKC=1000),
        [holding],
        TOTAL - 15_000_000,
        UNIVERSE,
        AS_OF,
        {"DGKC": 10_000},
    )
    assert result.final_quantities == {"LUCK": 1500, "DGKC": 500}
    assert result.conflicts == ()
    assert result.weights_bp["LUCK"] + result.weights_bp["DGKC"] == 2000
    _to_output(result, constraints, UNIVERSE)


def test_equity_ceiling_cuts_must_keep_with_conflicts() -> None:
    constraints = _constraints(max_equity="20", min_liquidity="20", max_single="20", max_sector="20")
    holdings = [
        Holding("LUCK", 1500, 10_000, must_keep=True),
        Holding("OGDC", 1500, 10_000, must_keep=True),
    ]
    result = rebalance(
        constraints, _targets(LUCK=500, OGDC=500), holdings, TOTAL - 30_000_000, UNIVERSE, AS_OF, {}
    )
    assert sum(bp for t, bp in result.weights_bp.items() if t != "CASH") <= 2000
    assert {c.ticker for c in result.conflicts} == {"LUCK", "OGDC"}
    assert {c.cap for c in result.conflicts} == {"equity_ceiling"}
    _to_output(result, constraints, UNIVERSE)


# --- universe and eligibility -------------------------------------------------


@pytest.mark.parametrize("must_keep", [False, True])
def test_held_ticker_outside_universe_is_sold(must_keep: bool) -> None:
    holding = Holding("ZZZ", 100, 1_000, must_keep=must_keep)
    result = rebalance(_constraints(), _targets(), [holding], TOTAL, UNIVERSE, AS_OF, {})
    assert "ZZZ" not in result.weights_bp
    assert result.actions["ZZZ"] == "sell"
    assert result.final_quantities["ZZZ"] == 0
    assert result.solver_used is True
    if must_keep:
        (conflict,) = result.conflicts
        assert conflict.cap == "universe"
        assert conflict.allowed_value_paisa == 0
        assert "not in the universe" in conflict.explanation
    else:
        assert result.conflicts == ()
    _assert_totals(result)


@pytest.mark.parametrize("must_keep", [False, True])
def test_held_ticker_not_eligible_is_sold(must_keep: bool) -> None:
    universe = _universe(
        _equity("LUCK", "Cement"),
        _equity("OLDCO", "Cement", listed_to=AS_OF - timedelta(days=1)),
    )
    holding = Holding("OLDCO", 100, 1_000, must_keep=must_keep)
    result = rebalance(
        _constraints(), _targets(OLDCO=500), [holding], TOTAL, universe, AS_OF, {}
    )
    assert "OLDCO" not in result.weights_bp
    assert result.actions["OLDCO"] == "sell"
    if must_keep:
        (conflict,) = result.conflicts
        assert conflict.cap == "listing_dates"
    else:
        assert result.conflicts == ()
    _assert_totals(result)


def test_target_ticker_outside_universe_is_rejected() -> None:
    with pytest.raises(SolverError, match="not in the universe"):
        rebalance(_constraints(), _targets(ZZZ=500), [], TOTAL, UNIVERSE, AS_OF, {})


# --- prices and lots ------------------------------------------------------------


def test_ticker_without_price_stays_in_cash() -> None:
    result = rebalance(_constraints(), _targets(LUCK=500), [], TOTAL, UNIVERSE, AS_OF, {})
    assert result.weights_bp == {"CASH": 10000}
    assert result.amounts_paisa == {"CASH": TOTAL}
    assert result.actions == {}
    assert any("LUCK has no price" in note for note in result.notes)


def test_reduction_with_board_lot_never_ends_above_target() -> None:
    universe = _universe(_equity("LUCK", "Cement", board_lot=100))
    holding = Holding("LUCK", 130, 100_000)  # 130 x PKR 1,000.00 = PKR 130,000.00
    constraints = _constraints(max_single="20")
    # total PKR 1,000,000.00; target 11% = PKR 110,000.00 = at most 110 shares.
    # 20 must go; rounded up to one lot of 100, so 30 (an odd lot) stay.
    result = rebalance(
        constraints, _targets(LUCK=1100), [holding], TOTAL - 13_000_000, universe, AS_OF, {}
    )
    assert result.final_quantities["LUCK"] == 30
    assert result.actions["LUCK"] == "reduce"
    assert result.amounts_paisa["LUCK"] <= 1100 * TOTAL // 10000


def test_weights_and_amounts_sum_exactly() -> None:
    holdings = [Holding("LUCK", 333, 12_345), Holding("HBL", 77, 98_765)]
    result = rebalance(
        _constraints(),
        _targets(LUCK=700, HBL=900, OGDC=850),
        holdings,
        12_345_678,
        UNIVERSE,
        AS_OF,
        {"OGDC": 23_456},
    )
    _assert_totals(result)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"investable_capital_paisa": -1},
        {"investable_capital_paisa": 1.5},
        {"target_weights_bp": {"CASH": 9999}},
        {"target_weights_bp": {"LUCK": -1, "CASH": 10001}},
        {"holdings": [Holding("LUCK", 0, 100)]},
        {"holdings": [Holding("LUCK", 1, 0)]},
        {"holdings": [Holding("LUCK", 1, 100), Holding("LUCK", 2, 100)]},
        {"holdings": [Holding("CASH", 1, 100)]},
        {"prices_paisa": {"ZZZ": 100}},
        {"prices_paisa": {"LUCK": 0}},
        {"holdings": [Holding("LUCK", 1, 100)], "prices_paisa": {"LUCK": 200}},
        {"investable_capital_paisa": 0},
    ],
)
def test_rejects_bad_input(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {
        "constraints": _constraints(),
        "target_weights_bp": _targets(),
        "holdings": [],
        "investable_capital_paisa": TOTAL,
        "universe": UNIVERSE,
        "as_of": AS_OF,
        "prices_paisa": {},
    }
    args.update(kwargs)
    with pytest.raises(SolverError):
        rebalance(**args)  # type: ignore[arg-type]


# --- property test ----------------------------------------------------------------

LOTS = (None, 1, 10, 100, 500)
OUTSIDE = "ZZZ"


@st.composite
def _cases(draw: st.DrawFn) -> dict[str, object]:
    n = draw(st.integers(min_value=1, max_value=8))
    equities = []
    for i in range(n):
        old = draw(st.booleans()) and draw(st.booleans())  # about 1 in 4 not eligible
        equities.append(
            _equity(
                f"T{i}",
                SECTORS[draw(st.integers(0, 2))],
                board_lot=draw(st.sampled_from(LOTS)),
                listed_to=AS_OF - timedelta(days=1) if old else None,
            )
        )
    universe = _universe(*equities)

    max_equity = draw(st.integers(0, 10000))
    min_liquidity = draw(st.integers(0, 10000 - max_equity))
    max_single = draw(st.integers(0, max_equity))
    max_sector = draw(st.integers(max_single, max_equity))
    constraints = RiskConstraints(
        risk_level="moderate",
        max_equity_pct=Decimal(max_equity) / 100,
        min_liquidity_pct=Decimal(min_liquidity) / 100,
        max_single_stock_pct=Decimal(max_single) / 100,
        max_sector_pct=Decimal(max_sector) / 100,
        time_horizon="medium",
    )

    targets: dict[str, int] = {}
    left = 10000
    for equity in equities:
        bp = draw(st.integers(0, left))
        targets[equity.ticker] = bp
        left -= bp
    targets["CASH"] = left

    holdings = []
    prices: dict[str, int] = {}
    for equity in equities:
        if draw(st.booleans()):
            holdings.append(
                Holding(
                    equity.ticker,
                    draw(st.integers(1, 5000)),
                    draw(st.integers(1, 200_000)),
                    draw(st.booleans()),
                )
            )
        elif draw(st.booleans()):
            prices[equity.ticker] = draw(st.integers(1, 200_000))
    if draw(st.booleans()):
        holdings.append(Holding(OUTSIDE, draw(st.integers(1, 5000)), draw(st.integers(1, 200_000)), draw(st.booleans())))

    capital = draw(st.integers(0, 10**10))
    if not holdings and capital == 0:
        capital = 1
    return {
        "constraints": constraints,
        "target_weights_bp": targets,
        "holdings": holdings,
        "investable_capital_paisa": capital,
        "universe": universe,
        "as_of": AS_OF,
        "prices_paisa": prices,
    }


@settings(max_examples=300, deadline=None)
@given(_cases())
def test_property_caps_totals_determinism_lots(case: dict[str, object]) -> None:
    result = rebalance(**case)  # type: ignore[arg-type]
    constraints: RiskConstraints = case["constraints"]  # type: ignore[assignment]
    universe: Universe = case["universe"]  # type: ignore[assignment]
    holdings: list[Holding] = case["holdings"]  # type: ignore[assignment]

    _assert_totals(result)
    assert all(v >= 0 for v in result.weights_bp.values())
    assert all(v >= 0 for v in result.amounts_paisa.values())

    eligible = {e.ticker: e for e in universe.eligible_at(AS_OF)}
    single = int((constraints.max_single_stock_pct * 100).to_integral_value(ROUND_FLOOR))
    sector_cap = int((constraints.max_sector_pct * 100).to_integral_value(ROUND_FLOOR))
    equity_cap = int((constraints.max_equity_pct * 100).to_integral_value(ROUND_FLOOR))
    min_cash = int((constraints.min_liquidity_pct * 100).to_integral_value(ROUND_CEILING))
    sector_sum: dict[str, int] = {}
    for ticker, bp in result.weights_bp.items():
        if ticker == "CASH":
            continue
        assert ticker in eligible
        assert bp <= single
        sector_sum[eligible[ticker].sector] = sector_sum.get(eligible[ticker].sector, 0) + bp
    assert all(bp <= sector_cap for bp in sector_sum.values())
    assert 10000 - result.weights_bp["CASH"] <= equity_cap
    assert result.weights_bp["CASH"] >= min_cash

    # Quantities and lots.
    lots = {e.ticker: e.board_lot for e in universe.equities}
    for ticker, final in result.final_quantities.items():
        current = result.current_quantities[ticker]
        assert final >= 0 and current >= 0
        lot = lots.get(ticker)
        if lot is not None:
            if final > current:
                assert (final - current) % lot == 0
            elif final < current and final > 0:
                assert (current - final) % lot == 0
    for holding in holdings:
        assert holding.ticker in result.actions

    # Same input, same output, whatever the holdings order.
    assert rebalance(**case) == result  # type: ignore[arg-type]
    reordered = dict(case, holdings=list(reversed(holdings)))
    assert rebalance(**reordered) == result  # type: ignore[arg-type]

    # The output schema accepts it.
    _to_output(result, constraints, universe)
