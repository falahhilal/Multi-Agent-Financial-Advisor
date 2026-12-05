"""Offline-model rebalance check against pinned company prices on Hugging Face.

Run from ``backend/``::

    python -m scripts.run_rebalance_check --as-of 2024-06-03
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from jobs import common  # noqa: E402
from jobs.company_as_of import records_as_of  # noqa: E402
from jobs.company_ingest import read_price_parquet  # noqa: E402
from app.agents.portfolio_constructor import PortfolioConstructor  # noqa: E402
from app.quant.params import load_allocation_params  # noqa: E402
from app.quant.universe import load_universe  # noqa: E402
from app.schemas.common import SourceCitation  # noqa: E402
from app.schemas.debate import DebateArgument, DebateOutput  # noqa: E402
from app.schemas.market_view import (  # noqa: E402
    MarketView,
    OverallStockView,
    SectorMarketView,
)
from app.schemas.portfolio import (  # noqa: E402
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PricedExistingHolding,
)
from app.schemas.risk_profiler import RiskConstraints  # noqa: E402

MANIFEST_PATH = BACKEND / "data_manifests" / "company_company_prices.json"
AS_OF_DEFAULT = date(2024, 6, 3)
SYNTHETIC_HOLDINGS = (
    ("HBL", Decimal("100"), Decimal("100"), True),
    ("UBL", Decimal("100"), Decimal("100"), False),
)
NEW_CASH_PKR = Decimal("250000")


class RebalanceCheckError(RuntimeError):
    """A pinned price file or deterministic check is unavailable."""


@dataclass(frozen=True)
class PriceQuote:
    ticker: str
    close_pkr: Decimal
    trade_date: date
    remote_path: str


def load_price_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Load the committed per-ticker paths and normalized-upload revision."""
    try:
        manifest: Any = json.loads(path.read_text(encoding="utf-8"))
        entries = manifest["extra"]["per_ticker"]
        normalized_prefix = manifest["extra"]["remote_paths"]["normalized"]
        revision = manifest["extra"]["upload_revisions"]["normalized"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RebalanceCheckError(
            f"company price manifest is missing required ticker paths or revision: {path}"
        ) from exc
    if not isinstance(entries, dict) or not isinstance(revision, str) or not revision:
        raise RebalanceCheckError("company price manifest has no normalized HF revision")
    return {
        "entries": entries,
        "normalized_prefix": normalized_prefix,
        "revision": revision,
    }


def price_file_path(ticker: str, manifest: dict[str, Any]) -> str:
    """Resolve the committed normalized path; do not invent a dataset path."""
    try:
        local_path = manifest["entries"][ticker]["normalized_path"]
        prefix = manifest["normalized_prefix"]
    except (KeyError, TypeError) as exc:
        raise RebalanceCheckError(
            f"no normalized company-price manifest path for ticker {ticker}"
        ) from exc
    partition_prefix = "processed/company_prices/"
    if not isinstance(local_path, str) or not local_path.startswith(partition_prefix):
        raise RebalanceCheckError(
            f"invalid normalized manifest path for ticker {ticker}: {local_path!r}"
        )
    suffix = local_path.removeprefix(partition_prefix)
    return f"{prefix.rstrip('/')}/{suffix}"


def load_price_quote(
    ticker: str,
    as_of: date,
    manifest: dict[str, Any],
    revision: str,
) -> PriceQuote:
    """Download a manifest-listed Parquet file at a pinned revision and filter it."""
    remote_path = price_file_path(ticker, manifest)
    try:
        local_path = common.hf_download(remote_path, revision=revision)
    except Exception as exc:
        raise RebalanceCheckError(
            f"HF price download/authentication failed for {ticker} at revision "
            f"{revision}: {exc}"
        ) from exc
    if local_path is None:
        raise RebalanceCheckError(
            f"HF price file missing for {ticker} at revision {revision}: {remote_path}"
        )
    try:
        rows = records_as_of(read_price_parquet(local_path), as_of)
    except Exception as exc:
        raise RebalanceCheckError(
            f"could not read normalized price file for {ticker} at revision "
            f"{revision}: {exc}"
        ) from exc
    eligible = [
        row
        for row in rows
        if row.ticker == ticker
        and row.currency == "PKR"
        and row.price_unit == "per_share"
    ]
    if not eligible:
        raise RebalanceCheckError(
            f"no PKR close for {ticker} on or before {as_of} at revision {revision}"
        )
    record = max(eligible, key=lambda row: row.trade_date)
    paisa = (record.close * 100).to_integral_value(rounding=ROUND_HALF_UP)
    return PriceQuote(
        ticker=ticker,
        close_pkr=paisa / Decimal(100),
        trade_date=record.trade_date,
        remote_path=remote_path,
    )


def latest_close_pkr(
    ticker: str,
    as_of: date,
    manifest: dict[str, Any],
    revision: str,
    quote_cache: dict[str, PriceQuote],
) -> Decimal:
    """Return the latest as-of close, cached with its trade date for reporting."""
    quote = quote_cache.get(ticker)
    if quote is None:
        quote = load_price_quote(ticker, as_of, manifest, revision)
        quote_cache[ticker] = quote
    return quote.close_pkr


class NoModel:
    """Satisfy the constructor protocol while making any generation fail loudly."""

    calls = 0

    def with_structured_output(self, _schema: type[object]) -> NoModel:
        return self

    def invoke(self, _messages: object) -> object:
        self.calls += 1
        raise AssertionError("rebalance check must never call a model")


def synthetic_inputs(
    as_of: date,
    now: datetime,
    manifest: dict[str, Any],
    revision: str,
    quote_cache: dict[str, PriceQuote],
) -> tuple[PortfolioConstructorInput, PortfolioBuildContext]:
    """Create made-up constraints, debate and positions; prices remain sourced."""
    universe = load_universe()
    source_id = f"company-prices-{revision}"
    source = SourceCitation(
        source_id=source_id,
        source_name=f"Private HF company prices, revision {revision}",
        retrieved_at=now,
    )
    holdings = []
    for ticker, quantity, average, must_keep in SYNTHETIC_HOLDINGS:
        current = latest_close_pkr(ticker, as_of, manifest, revision, quote_cache)
        holdings.append(
            PricedExistingHolding(
                ticker=ticker,
                quantity=quantity,
                average_purchase_price_pkr=average,
                current_price_pkr=current,
                price_source_citation_id=source_id,
                must_keep=must_keep,
            )
        )

    constraints = RiskConstraints(
        risk_level="moderate",
        max_equity_pct=Decimal("60"),
        min_liquidity_pct=Decimal("20"),
        max_single_stock_pct=Decimal("10"),
        max_sector_pct=Decimal("20"),
        time_horizon="medium",
        behavioral_flags=["synthetic_rebalance_check"],
    )
    market_view = MarketView(
        sector_views=[
            SectorMarketView(
                sector=sector,
                stance="neutral",
                confidence_score=Decimal("0.5"),
                source_citation_ids=["synthetic-debate"],
            )
            for sector in universe.sectors()
        ],
        overall_stock_view=OverallStockView(
            view="hold",
            confidence_score=Decimal("0.5"),
            source_citation_ids=["synthetic-debate"],
        ),
    )
    debate_source = SourceCitation(
        source_id="synthetic-debate",
        source_name="Synthetic debate fixture",
        retrieved_at=now,
    )
    debate = DebateOutput(
        status="success",
        as_of_date=as_of,
        debate_summary="Synthetic neutral views for the rebalance check.",
        arguments=[
            DebateArgument(
                argument_id="synthetic-A1",
                round_number=1,
                agent="macro",
                claim="Synthetic macro position.",
                supporting_reason="Synthetic test input.",
            )
        ],
        market_view=market_view,
        winning_agent="consensus",
        confidence_score=Decimal("0.5"),
        source_citations=[debate_source],
        warnings=["Synthetic demo inputs; not investment advice."],
    )
    return (
        PortfolioConstructorInput(
            as_of_date=as_of,
            risk_constraints=constraints,
            debate_output=debate,
        ),
        PortfolioBuildContext(
            as_of_date=as_of,
            portfolio_mode="rebalance",
            investable_capital_pkr=NEW_CASH_PKR,
            existing_holdings=holdings,
            source_citations=[source],
        ),
    )


def run_check(as_of: date, revision: str | None = None) -> tuple[object, str, dict[str, PriceQuote], NoModel]:
    manifest = load_price_manifest()
    used_revision = revision or manifest["revision"]
    now = datetime.combine(as_of, time.min, tzinfo=UTC)
    quotes: dict[str, PriceQuote] = {}
    constructor_input, context = synthetic_inputs(
        as_of, now, manifest, used_revision, quotes
    )

    def lookup(ticker: str, price_as_of: date) -> Decimal:
        return latest_close_pkr(
            ticker, price_as_of, manifest, used_revision, quotes
        )

    model = NoModel()
    constructor = PortfolioConstructor(
        model,
        now=lambda: now,
        model_id="disabled",
        universe=load_universe(),
        params=load_allocation_params(),
        price_lookup=lookup,
    )
    output = constructor.run(constructor_input, context)
    return output, used_revision, quotes, model


def print_result(output: object, revision: str, quotes: dict[str, PriceQuote]) -> None:
    """Print the synthetic positions, sourced prices and deterministic result."""
    print(f"HF dataset: {common.HF_REPO}")
    print(f"HF revision: {revision}")
    print(f"As of: {output.as_of_date}")  # type: ignore[attr-defined]
    actions = {
        action.ticker: action
        for action in output.holding_actions  # type: ignore[attr-defined]
    }
    held_tickers = {item[0] for item in SYNTHETIC_HOLDINGS}
    print("\nExisting holdings:")
    for original in SYNTHETIC_HOLDINGS:
        ticker, quantity, average_price, must_keep = original
        quote = quotes.get(ticker)
        if quote is None:
            raise RebalanceCheckError(f"missing downloaded price quote for holding {ticker}")
        action = actions.get(ticker)
        if action is None:
            raise RebalanceCheckError(f"rebalance output has no action for existing holding {ticker}")
        print(
            f"  {ticker}: quantity={quantity}, average_purchase_price_pkr="
            f"{average_price}, must_keep={must_keep}; close_pkr={quote.close_pkr}, "
            f"trade_date={quote.trade_date}; action={action.action}, "
            f"{action.current_quantity} -> {action.recommended_quantity}"
        )
        print(
            f"    file={quote.remote_path}"
        )

    target_tickers = sorted(set(quotes) - held_tickers)
    print("\nNew target tickers:")
    if not target_tickers:
        print("  none")
    for ticker in target_tickers:
        quote = quotes[ticker]
        action = actions.get(ticker)
        action_text = (
            f"; action={action.action}, {action.current_quantity} -> "
            f"{action.recommended_quantity}"
            if action is not None
            else ""
        )
        print(
            f"  {ticker}: close_pkr={quote.close_pkr}, trade_date={quote.trade_date}"
            f"{action_text}; file={quote.remote_path}"
        )
    print("\nHolding actions:")
    for action in output.holding_actions:  # type: ignore[attr-defined]
        print(
            f"  {action.ticker}: {action.action}; "
            f"{action.current_quantity} -> {action.recommended_quantity}; "
            f"{action.rationale}"
        )
    print("\nFinal weights:")
    for line in output.allocations:  # type: ignore[attr-defined]
        print(
            f"  {line.ticker}: {line.weight_pct}% ({line.amount_pkr} PKR); "
            f"{line.rationale}"
        )
    print("\nAudit trail:")
    for entry in output.audit_trail:  # type: ignore[attr-defined]
        print(
            f"  {entry.sequence}. {entry.step}: {entry.explanation} "
            f"[citations: {', '.join(entry.source_citation_ids)}]"
        )
    print("\nWarnings:")
    for warning in output.warnings:  # type: ignore[attr-defined]
        print(f"  - {warning}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--as-of", type=date.fromisoformat, default=AS_OF_DEFAULT)
    parser.add_argument(
        "--revision",
        help="pin another HF dataset revision (default: committed normalized upload revision)",
    )
    args = parser.parse_args(argv)
    output, revision, quotes, model = run_check(args.as_of, args.revision)
    if model.calls:
        raise AssertionError("model was called during deterministic rebalance check")
    print_result(output, revision, quotes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
