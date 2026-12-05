from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.metrics import (  # noqa: E402  (needs the sys.path line above)
    MetricsError,
    PriceSeries,
    annualised_volatility,
    build_report,
    correlation,
    cumulative_return,
    daily_returns,
    max_drawdown,
    momentum,
    sharpe_ratio,
)
from app.quant.params import MetricsParams, load_metrics_params  # noqa: E402

START = date(2024, 1, 1)
AS_OF = date(2030, 1, 1)
PARAMS = load_metrics_params()


def _series(*closes: str | Decimal, start: date = START) -> PriceSeries:
    return tuple((start + timedelta(days=i), Decimal(c)) for i, c in enumerate(closes))


def _from_returns(returns: list[Decimal], first: Decimal = Decimal(100)) -> PriceSeries:
    closes = [first]
    for r in returns:
        closes.append(closes[-1] * (1 + r))
    return _series(*closes)


HAND = _series("100", "102", "101", "105", "103")
# 25 varied daily returns, all well inside (-1, 1).
RETURNS = [Decimal(x) for x in (
    "0.01", "-0.02", "0.015", "0.003", "-0.007", "0.02", "-0.011", "0.004", "0.009",
    "-0.013", "0.006", "0.012", "-0.004", "-0.009", "0.017", "0.002", "-0.016",
    "0.008", "0.011", "-0.003", "0.005", "-0.010", "0.014", "-0.006", "0.001",
)]


# --- hand-calculated values ---------------------------------------------------


def test_hand_calculated_returns_cumulative_and_drawdown() -> None:
    assert daily_returns(HAND, AS_OF) == (
        Decimal("0.020000"),  # 102/100 - 1
        Decimal("-0.009804"),  # 101/102 - 1 = -0.0098039...
        Decimal("0.039604"),  # 105/101 - 1 = 0.0396039...
        Decimal("-0.019048"),  # 103/105 - 1 = -0.0190476...
    )
    assert cumulative_return(HAND, AS_OF) == Decimal("0.030000")
    # Largest fall is 105 -> 103 = 2/105; the 102 -> 101 fall is smaller.
    assert max_drawdown(HAND, AS_OF) == Decimal("0.019048")
    assert max_drawdown(_series("100", "102", "101"), AS_OF) == Decimal("0.009804")


def test_drawdown_of_quarter() -> None:
    assert max_drawdown(_series("100", "120", "90"), AS_OF) == Decimal("0.250000")


def test_rising_series_has_zero_drawdown() -> None:
    assert max_drawdown(_series("1", "2", "3"), AS_OF) == Decimal("0.000000")


def test_hand_calculated_volatility_and_sharpe() -> None:
    # Returns 0.1 and -0.1: mean 0, sample variance 0.02, vol = sqrt(0.02 x 245) = sqrt(4.9).
    series = _series("100", "110", "99")
    assert annualised_volatility(series, AS_OF, PARAMS) == Decimal("2.213594")
    assert sharpe_ratio(series, AS_OF, PARAMS) == Decimal("0.000000")
    # (0 x 245 - 0.05) / 2.2135943... = -0.0225878...
    assert sharpe_ratio(series, AS_OF, PARAMS, Decimal("0.05")) == Decimal("-0.022588")


def test_constant_series_has_zero_vol_and_no_sharpe() -> None:
    series = _series("50", "50", "50", "50")
    assert annualised_volatility(series, AS_OF, PARAMS) == Decimal("0.000000")
    assert sharpe_ratio(series, AS_OF, PARAMS) is None
    report = build_report(series, AS_OF, PARAMS)
    assert report.sharpe_ratio is None
    assert report.annualised_volatility == Decimal("0.000000")


def test_volatility_needs_two_returns() -> None:
    with pytest.raises(MetricsError, match="at least 2 returns"):
        annualised_volatility(_series("100", "101"), AS_OF, PARAMS)


def test_momentum() -> None:
    assert momentum(HAND, AS_OF, 2) == Decimal("0.019802")  # 103/101 - 1
    assert momentum(HAND, AS_OF, 4) == Decimal("0.030000")  # 103/100 - 1
    with pytest.raises(MetricsError, match="needs 6 prices"):
        momentum(HAND, AS_OF, 5)
    with pytest.raises(MetricsError, match="at least 1"):
        momentum(HAND, AS_OF, 0)
    with pytest.raises(MetricsError, match="integer"):
        momentum(HAND, AS_OF, True)


# --- correlation ---------------------------------------------------------------


def test_perfect_positive_correlation() -> None:
    a = _from_returns(RETURNS)
    b = tuple((d, c * 3) for d, c in a)  # same returns
    assert correlation(a, b, AS_OF) == Decimal("1.000000")


def test_perfect_negative_correlation() -> None:
    a = _from_returns(RETURNS)
    b = _from_returns([-r for r in RETURNS])
    assert correlation(a, b, AS_OF) == Decimal("-1.000000")


def test_correlation_uses_common_dates_only() -> None:
    a = _from_returns(RETURNS)
    # b has an extra leading date a lacks; after cutting to common dates it
    # carries exactly a's returns.
    b = ((START - timedelta(days=1), Decimal("7")),) + tuple((d, c * 2) for d, c in a)
    assert correlation(a, b, AS_OF) == Decimal("1.000000")


def test_correlation_needs_twenty_common_returns() -> None:
    a = _from_returns(RETURNS[:19])  # 20 prices, 19 returns
    with pytest.raises(MetricsError, match="at least 20 common returns"):
        correlation(a, a, AS_OF)
    disjoint = tuple((d + timedelta(days=1000), c) for d, c in _from_returns(RETURNS))
    with pytest.raises(MetricsError, match="at least 20 common returns"):
        correlation(_from_returns(RETURNS), disjoint, AS_OF)


def test_correlation_with_zero_variance_is_none() -> None:
    a = _from_returns(RETURNS)
    flat = tuple((d, Decimal("10")) for d, _ in a)
    assert correlation(a, flat, AS_OF) is None
    assert correlation(flat, a, AS_OF) is None


# --- report ---------------------------------------------------------------------


def test_build_report() -> None:
    report = build_report(HAND, AS_OF, PARAMS)
    assert report.as_of == AS_OF
    assert report.start_date == START
    assert report.end_date == START + timedelta(days=4)
    assert report.price_count == 5
    assert report.cumulative_return == Decimal("0.030000")
    assert report.max_drawdown == Decimal("0.019048")
    assert report.annualised_volatility == annualised_volatility(HAND, AS_OF, PARAMS)
    assert report.sharpe_ratio == sharpe_ratio(HAND, AS_OF, PARAMS)
    assert report.risk_free_annual == Decimal("0.000000")
    assert report.params_version == "metrics_v1"
    assert report.notes == ("prices are unadjusted for splits and dividends",)
    with pytest.raises(FrozenInstanceError):
        report.max_drawdown = Decimal(0)  # type: ignore[misc]


# --- Rule 6 and input validation ---------------------------------------------------

LAST = HAND[-1][0]

CALLS: list[Callable[[date], Any]] = [
    lambda as_of: daily_returns(HAND, as_of),
    lambda as_of: cumulative_return(HAND, as_of),
    lambda as_of: annualised_volatility(HAND, as_of, PARAMS),
    lambda as_of: sharpe_ratio(HAND, as_of, PARAMS),
    lambda as_of: max_drawdown(HAND, as_of),
    lambda as_of: correlation(_from_returns(RETURNS), _from_returns(RETURNS), as_of),
    lambda as_of: momentum(HAND, as_of, 1),
    lambda as_of: build_report(HAND, as_of, PARAMS),
]


@pytest.mark.parametrize("call", CALLS)
def test_as_of_before_last_date_raises(call: Callable[[date], Any]) -> None:
    with pytest.raises(MetricsError, match="lookahead"):
        call(START + timedelta(days=3))


def test_as_of_equal_to_last_date_is_allowed() -> None:
    assert cumulative_return(HAND, LAST) == Decimal("0.030000")


@pytest.mark.parametrize(
    ("series", "message"),
    [
        (((date(2024, 1, 2), Decimal(1)), (date(2024, 1, 1), Decimal(2))), "not ascending"),
        (((date(2024, 1, 1), Decimal(1)), (date(2024, 1, 1), Decimal(2))), "duplicate"),
        (((date(2024, 1, 1), Decimal(1)), (date(2024, 1, 2), Decimal(0))), "above 0"),
        (((date(2024, 1, 1), Decimal(-1)), (date(2024, 1, 2), Decimal(2))), "above 0"),
        (((date(2024, 1, 1), 1.5), (date(2024, 1, 2), Decimal(2))), "finite Decimal"),
        (((date(2024, 1, 1), Decimal("NaN")), (date(2024, 1, 2), Decimal(2))), "finite Decimal"),
        (((date(2024, 1, 1), Decimal(1)),), "at least 2 prices"),
        ((), "at least 2 prices"),
        ([(date(2024, 1, 1), Decimal(1)), (date(2024, 1, 2), Decimal(2))], "tuple"),
        (((date(2024, 1, 1), Decimal(1)), ("2024-01-02", Decimal(2))), "must be a date"),
    ],
)
def test_invalid_series_raises(series: Any, message: str) -> None:
    with pytest.raises(MetricsError, match=message):
        cumulative_return(series, AS_OF)


def test_invalid_params_and_rate_raise() -> None:
    with pytest.raises(MetricsError, match="MetricsParams"):
        annualised_volatility(HAND, AS_OF, {"trading_days_per_year": 245})  # type: ignore[arg-type]
    with pytest.raises(MetricsError, match="risk_free_annual"):
        sharpe_ratio(HAND, AS_OF, PARAMS, 0.05)  # type: ignore[arg-type]


def test_params_value_is_used() -> None:
    series = _series("100", "110", "99")
    one_day = MetricsParams(version="t", source="t", trading_days_per_year=1)
    # sqrt(0.02) = 0.1414213...
    assert annualised_volatility(series, AS_OF, one_day) == Decimal("0.141421")


# --- properties ---------------------------------------------------------------------

PRICES = st.decimals(
    min_value=Decimal("0.01"),
    max_value=Decimal("100000"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)


@settings(max_examples=200, deadline=None)
@given(st.lists(PRICES, min_size=2, max_size=60))
def test_drawdown_is_between_zero_and_one(closes: list[Decimal]) -> None:
    assert Decimal(0) <= max_drawdown(_series(*closes), AS_OF) <= Decimal(1)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(PRICES, min_size=21, max_size=60),
    st.lists(PRICES, min_size=21, max_size=60),
)
def test_correlation_is_between_minus_one_and_one(a: list[Decimal], b: list[Decimal]) -> None:
    result = correlation(_series(*a), _series(*b), AS_OF)
    assert result is None or Decimal(-1) <= result <= Decimal(1)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(PRICES, min_size=21, max_size=60),
    st.lists(PRICES, min_size=21, max_size=60),
    st.integers(min_value=1, max_value=20),
)
def test_same_input_gives_same_output(
    a: list[Decimal], b: list[Decimal], lookback: int
) -> None:
    sa, sb = _series(*a), _series(*b)
    assert build_report(sa, AS_OF, PARAMS) == build_report(sa, AS_OF, PARAMS)
    assert daily_returns(sa, AS_OF) == daily_returns(sa, AS_OF)
    assert correlation(sa, sb, AS_OF) == correlation(sa, sb, AS_OF)
    assert momentum(sa, AS_OF, lookback) == momentum(sa, AS_OF, lookback)
