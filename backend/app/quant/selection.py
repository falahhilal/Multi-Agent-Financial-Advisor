"""Deterministic stock weights inside one sector (Rule 3). Rule ``selection_v1``.

Pure arithmetic on ``Decimal``; no float, no model, no network, no data reads.
The caller passes price series already cut at ``as_of`` (Rule 6); a series
that ends after ``as_of`` is an error, never a fallback.

Rule (v1, author judgment):
- weight_i = (1 / vol_i) / sum_j (1 / vol_j), with vol from
  ``metrics.annualised_volatility``.
- If any eligible stock in the sector has no series, fewer than
  ``min_returns`` daily returns, or zero volatility, the whole sector gets
  equal weights and a note names each such stock.

Every fraction is rounded half-even to 12 decimal places, then the leftover is
added to the largest fraction (first in universe order on ties), so the
fractions sum to exactly 1 in any Decimal context.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from .metrics import PriceSeries, annualised_volatility, daily_returns
from .params import MetricsParams
from .selection_params import SelectionParams, load_selection_params
from .universe import Equity, Universe

# Working precision for intermediate Decimal arithmetic, as in allocation.py.
_PRECISION = 50
WEIGHT_PLACES = Decimal("1e-12")

ZERO = Decimal(0)
ONE = Decimal(1)


class SelectionError(ValueError):
    """The inputs cannot produce within-sector weights."""


def within_sector_weights(
    sector_equities: Sequence[Equity],
    prices: Mapping[str, PriceSeries],
    as_of: date,
    metrics_params: MetricsParams,
    params: SelectionParams | None = None,
) -> tuple[dict[str, Decimal], list[str]]:
    """Fractions of one sector's money per ticker (sum exactly 1), plus notes.

    ``sector_equities`` are the sector's stocks eligible at ``as_of``, in
    universe order. ``prices`` may lack some tickers. ``params`` defaults to the
    committed ``selection_v1.yaml``. Same input, same output.
    """
    if params is None:
        params = load_selection_params()
    with localcontext(Context(prec=_PRECISION)):
        return _within_sector(sector_equities, prices, as_of, metrics_params, params)


def universe_sector_weights(
    universe: Universe,
    prices: Mapping[str, PriceSeries],
    as_of: date,
    metrics_params: MetricsParams,
    params: SelectionParams | None = None,
) -> tuple[dict[str, dict[str, Decimal]], list[str]]:
    """``within_sector_weights`` for every sector with an eligible stock at ``as_of``.

    Returns sector -> ticker -> fraction, ready for
    ``allocate_new_portfolio(..., within_sector_weights=...)``. Sectors with no
    eligible stock are left out; allocation gives them 0%.
    """
    if params is None:
        params = load_selection_params()
    eligible = universe.eligible_at(as_of)
    result: dict[str, dict[str, Decimal]] = {}
    notes: list[str] = []
    for sector in universe.sectors():
        stocks = [e for e in eligible if e.sector == sector]
        if not stocks:
            continue
        weights, sector_notes = within_sector_weights(
            stocks, prices, as_of, metrics_params, params
        )
        result[sector] = weights
        notes.extend(sector_notes)
    return result, notes


def inverse_volatility_weights(vols: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """(1 / vol_i) / sum_j (1 / vol_j), in mapping order; every vol must be above 0."""
    with localcontext(Context(prec=_PRECISION)):
        if not vols:
            raise SelectionError("no volatilities to weight")
        for ticker, vol in vols.items():
            if not isinstance(vol, Decimal) or not vol.is_finite() or vol <= ZERO:
                raise SelectionError(f"{ticker}: volatility must be a finite Decimal above 0")
        return _normalise({ticker: ONE / vol for ticker, vol in vols.items()})


def normalise(values: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """Fractions proportional to ``values`` (equal if all are 0), 12 decimal
    places, summing to exactly 1. Values must be finite and not negative."""
    with localcontext(Context(prec=_PRECISION)):
        return _normalise(values)


def _normalise(values: Mapping[str, Decimal]) -> dict[str, Decimal]:
    order = list(values)
    if not order:
        raise SelectionError("nothing to normalise")
    for key in order:
        value = values[key]
        if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
            raise SelectionError(f"{key}: value must be a finite Decimal, not negative")
    total = sum((values[k] for k in order), ZERO)
    if total == ZERO:
        raw = {k: ONE / len(order) for k in order}
    else:
        raw = {k: values[k] / total for k in order}
    fractions = {k: raw[k].quantize(WEIGHT_PLACES, rounding=ROUND_HALF_EVEN) for k in order}
    largest = max(order, key=lambda k: (fractions[k], -order.index(k)))
    fractions[largest] += ONE - sum((fractions[k] for k in order), ZERO)
    return fractions


def _within_sector(
    sector_equities: Sequence[Equity],
    prices: Mapping[str, PriceSeries],
    as_of: date,
    metrics_params: MetricsParams,
    params: SelectionParams,
) -> tuple[dict[str, Decimal], list[str]]:
    equities = tuple(sector_equities)
    if not equities:
        raise SelectionError("a sector needs at least one eligible stock")
    sectors = {e.sector for e in equities}
    if len(sectors) != 1:
        raise SelectionError(f"stocks from more than one sector: {sorted(sectors)}")
    (sector,) = sectors
    tickers = [e.ticker for e in equities]
    if len(tickers) != len(set(tickers)):
        raise SelectionError(f"{sector}: duplicate tickers")
    for e in equities:
        if (e.listed_from is not None and e.listed_from > as_of) or (
            e.listed_to is not None and e.listed_to < as_of
        ):
            raise SelectionError(f"{e.ticker} is not eligible on {as_of.isoformat()}")

    problems: list[str] = []
    vols: dict[str, Decimal] = {}
    for ticker in tickers:
        series = prices.get(ticker)
        if series is None:
            problems.append(f"{ticker} has no price series")
            continue
        count = _return_count(ticker, series, as_of)
        if count < params.min_returns:
            problems.append(
                f"{ticker} has only {count} daily returns ({params.min_returns} needed)"
            )
            continue
        vol = annualised_volatility(series, as_of, metrics_params)
        if vol == ZERO:
            problems.append(f"{ticker} has zero volatility")
            continue
        vols[ticker] = vol

    if problems:
        weights = _normalise({t: ONE for t in tickers})
        return weights, [
            f"{sector}: equal weights for its {len(tickers)} stocks, because "
            f"{'; '.join(problems)}."
        ]

    weights = _normalise({t: ONE / vols[t] for t in tickers})
    shares = ", ".join(f"{t} {_pct(weights[t])}" for t in tickers)
    return weights, [
        f"{sector}: weighted by inverse annualised volatility of the daily "
        f"returns supplied up to {as_of.isoformat()} ({shares})."
    ]


def _return_count(ticker: str, series: PriceSeries, as_of: date) -> int:
    """Number of daily returns; validates the series (including lookahead)."""
    if not isinstance(series, tuple):
        raise SelectionError(f"{ticker}: price series must be a tuple of (date, close) pairs")
    if len(series) >= 2:
        return len(daily_returns(series, as_of))
    if series:
        item = series[0]
        if not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[0], date):
            raise SelectionError(f"{ticker}: item 0 must be a (date, close) pair")
        if item[0] > as_of:
            raise SelectionError(
                f"{ticker}: series ends {item[0].isoformat()}, after as_of "
                f"{as_of.isoformat()} (lookahead)"
            )
    return 0


def _pct(fraction: Decimal) -> str:
    """Plain percentage for notes, at most two decimals."""
    return f"{(fraction * 100).quantize(Decimal('0.01')).normalize():f}%"
