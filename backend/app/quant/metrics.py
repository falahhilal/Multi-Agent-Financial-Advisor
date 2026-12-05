"""Deterministic price metrics (Rule 3). Pure arithmetic on ``Decimal``.

Standard library only: no numpy, pandas or scipy, no float, no data reads, no
model, no network. Intermediate arithmetic runs at 50 significant digits; every
returned number is quantized to 6 decimal places (half-even).

A ``PriceSeries`` is a tuple of ``(date, close)`` pairs: ascending dates, no
duplicates, every close a finite ``Decimal`` above 0. Prices are taken as
given: they are not adjusted for splits or dividends.

Rule 6: every function takes ``as_of`` and refuses a series whose last date is
after it. Nothing here trims the series; the caller passes only prices that
were public at ``as_of``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from .params import MetricsParams

PriceSeries = tuple[tuple[date, Decimal], ...]

NOTES = ("prices are unadjusted for splits and dividends",)
MIN_CORRELATION_RETURNS = 20
# Working precision for intermediate Decimal arithmetic, as in allocation.py.
_PRECISION = 50
_PLACES = Decimal("0.000001")

ZERO = Decimal(0)
ONE = Decimal(1)


class MetricsError(ValueError):
    """The inputs cannot produce the metric."""


@dataclass(frozen=True)
class MetricsReport:
    as_of: date
    start_date: date
    end_date: date
    price_count: int
    cumulative_return: Decimal
    annualised_volatility: Decimal
    sharpe_ratio: Decimal | None  # None when volatility is 0
    max_drawdown: Decimal
    risk_free_annual: Decimal
    params_version: str
    notes: tuple[str, ...]


def daily_returns(series: PriceSeries, as_of: date) -> tuple[Decimal, ...]:
    """Simple return from each close to the next: close[i] / close[i-1] - 1."""
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        return tuple(_q(r) for r in _returns(closes))


def cumulative_return(series: PriceSeries, as_of: date) -> Decimal:
    """Last close / first close - 1."""
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        return _q(closes[-1] / closes[0] - ONE)


def annualised_volatility(series: PriceSeries, as_of: date, params: MetricsParams) -> Decimal:
    """Sample standard deviation (n - 1) of daily returns x sqrt(trading days per year)."""
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        _check_params(params)
        return _q(_annual_vol(_returns(closes), params))


def sharpe_ratio(
    series: PriceSeries,
    as_of: date,
    params: MetricsParams,
    risk_free_annual: Decimal = ZERO,
) -> Decimal | None:
    """(mean daily return x days per year - risk_free_annual) / annualised volatility.

    ``None`` when volatility is 0.
    """
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        _check_params(params)
        _check_rate(risk_free_annual)
        return _sharpe(_returns(closes), params, risk_free_annual)


def max_drawdown(series: PriceSeries, as_of: date) -> Decimal:
    """Largest fall from a running peak, as a positive fraction (0.25 = 25%)."""
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        return _q(_drawdown(closes))


def correlation(series_a: PriceSeries, series_b: PriceSeries, as_of: date) -> Decimal | None:
    """Pearson correlation of daily returns on the dates both series share.

    Both series are first cut to their common dates, then returns are taken
    between consecutive common dates, so each pair of returns covers the same
    interval. Raises if there are fewer than 20 common returns; ``None`` if
    either side's returns have zero variance.
    """
    with localcontext(Context(prec=_PRECISION)):
        dates_a, closes_a = _validate(series_a, as_of)
        dates_b, closes_b = _validate(series_b, as_of)
        by_date_a = dict(zip(dates_a, closes_a))
        by_date_b = dict(zip(dates_b, closes_b))
        common = sorted(set(by_date_a) & set(by_date_b))
        returns_a = _returns([by_date_a[d] for d in common])
        returns_b = _returns([by_date_b[d] for d in common])
        if len(returns_a) < MIN_CORRELATION_RETURNS:
            raise MetricsError(
                f"correlation needs at least {MIN_CORRELATION_RETURNS} common returns, "
                f"got {len(returns_a)}"
            )
        if _all_equal(returns_a) or _all_equal(returns_b):
            return None
        mean_a = sum(returns_a, ZERO) / len(returns_a)
        mean_b = sum(returns_b, ZERO) / len(returns_b)
        dev_a = [r - mean_a for r in returns_a]
        dev_b = [r - mean_b for r in returns_b]
        cov = sum((x * y for x, y in zip(dev_a, dev_b)), ZERO)
        var_a = sum((x * x for x in dev_a), ZERO)
        var_b = sum((y * y for y in dev_b), ZERO)
        return _q(cov / (var_a * var_b).sqrt())


def momentum(series: PriceSeries, as_of: date, lookback_days: int) -> Decimal:
    """Compound return over the last ``lookback_days`` returns:
    close[-1] / close[-1 - lookback_days] - 1."""
    with localcontext(Context(prec=_PRECISION)):
        _, closes = _validate(series, as_of)
        if isinstance(lookback_days, bool) or not isinstance(lookback_days, int):
            raise MetricsError("lookback_days must be an integer")
        if lookback_days < 1:
            raise MetricsError(f"lookback_days must be at least 1, got {lookback_days}")
        if len(closes) < lookback_days + 1:
            raise MetricsError(
                f"momentum over {lookback_days} returns needs {lookback_days + 1} prices, "
                f"got {len(closes)}"
            )
        return _q(closes[-1] / closes[-1 - lookback_days] - ONE)


def build_report(series: PriceSeries, as_of: date, params: MetricsParams) -> MetricsReport:
    """Every single-series metric, with a risk-free rate of 0. Same input, same output."""
    with localcontext(Context(prec=_PRECISION)):
        dates, closes = _validate(series, as_of)
        _check_params(params)
        returns = _returns(closes)
        return MetricsReport(
            as_of=as_of,
            start_date=dates[0],
            end_date=dates[-1],
            price_count=len(closes),
            cumulative_return=_q(closes[-1] / closes[0] - ONE),
            annualised_volatility=_q(_annual_vol(returns, params)),
            sharpe_ratio=_sharpe(returns, params, ZERO),
            max_drawdown=_q(_drawdown(closes)),
            risk_free_annual=_q(ZERO),
            params_version=params.version,
            notes=NOTES,
        )


def _validate(series: PriceSeries, as_of: date) -> tuple[list[date], list[Decimal]]:
    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise MetricsError("as_of must be a date")
    if not isinstance(series, tuple):
        raise MetricsError("price series must be a tuple of (date, close) pairs")
    if len(series) < 2:
        raise MetricsError(f"price series needs at least 2 prices, got {len(series)}")
    dates: list[date] = []
    closes: list[Decimal] = []
    for index, item in enumerate(series):
        if not isinstance(item, tuple) or len(item) != 2:
            raise MetricsError(f"item {index} must be a (date, close) pair")
        day, close = item
        if isinstance(day, datetime) or not isinstance(day, date):
            raise MetricsError(f"item {index}: date must be a date")
        if not isinstance(close, Decimal) or not close.is_finite():
            raise MetricsError(f"item {index}: close must be a finite Decimal")
        if close <= ZERO:
            raise MetricsError(f"{day.isoformat()}: close must be above 0, got {close}")
        if dates and day == dates[-1]:
            raise MetricsError(f"duplicate date {day.isoformat()}")
        if dates and day < dates[-1]:
            raise MetricsError(f"dates not ascending at {day.isoformat()}")
        dates.append(day)
        closes.append(close)
    if dates[-1] > as_of:
        raise MetricsError(
            f"series ends {dates[-1].isoformat()}, after as_of {as_of.isoformat()} (lookahead)"
        )
    return dates, closes


def _check_params(params: MetricsParams) -> None:
    if not isinstance(params, MetricsParams):
        raise MetricsError("params must be MetricsParams")


def _check_rate(rate: Decimal) -> None:
    if not isinstance(rate, Decimal) or not rate.is_finite():
        raise MetricsError("risk_free_annual must be a finite Decimal")


def _returns(closes: list[Decimal]) -> list[Decimal]:
    return [closes[i] / closes[i - 1] - ONE for i in range(1, len(closes))]


def _all_equal(values: list[Decimal]) -> bool:
    return all(v == values[0] for v in values)


def _annual_vol(returns: list[Decimal], params: MetricsParams) -> Decimal:
    if len(returns) < 2:
        raise MetricsError(
            f"volatility needs at least 2 returns (3 prices), got {len(returns)}"
        )
    if _all_equal(returns):
        # Exactly zero; avoids a rounding residue from the mean.
        return ZERO
    mean = sum(returns, ZERO) / len(returns)
    variance = sum(((r - mean) ** 2 for r in returns), ZERO) / (len(returns) - 1)
    return variance.sqrt() * Decimal(params.trading_days_per_year).sqrt()


def _sharpe(returns: list[Decimal], params: MetricsParams, risk_free: Decimal) -> Decimal | None:
    vol = _annual_vol(returns, params)
    if vol == ZERO:
        return None
    mean = sum(returns, ZERO) / len(returns)
    return _q((mean * params.trading_days_per_year - risk_free) / vol)


def _drawdown(closes: list[Decimal]) -> Decimal:
    peak = closes[0]
    worst = ZERO
    for close in closes:
        if close > peak:
            peak = close
        worst = max(worst, (peak - close) / peak)
    return worst


def _q(value: Decimal) -> Decimal:
    """Six decimal places, half-even; negative zero becomes zero."""
    result = value.quantize(_PLACES, rounding=ROUND_HALF_EVEN)
    return result.copy_abs() if result.is_zero() else result
