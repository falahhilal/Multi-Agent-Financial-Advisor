from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from jobs.company_ingest import write_price_parquet
from jobs.company_schemas import DailyOHLCV
from scripts import run_rebalance_check as check

AS_OF = date(2024, 6, 3)
REVISION = "normalized-revision-test"


def _manifest(tickers: tuple[str, ...] = ("HBL",)) -> dict[str, object]:
    return {
        "entries": {
            ticker: {
                "normalized_path": (
                    f"processed/company_prices/ticker={ticker}/prices.parquet"
                )
            }
            for ticker in tickers
        },
        "normalized_prefix": "company/prices/normalized/",
        "revision": REVISION,
    }


def _record(ticker: str, day: date, close: str) -> DailyOHLCV:
    price = Decimal(close)
    return DailyOHLCV(
        ticker=ticker,
        trade_date=day,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=1000,
        currency="PKR",
        price_unit="per_share",
        volume_unit="shares",
        source="synthetic price fixture",
        fetched_at=datetime(2024, 6, 5, tzinfo=timezone.utc),
    )


def test_manifest_path_uses_committed_partition_and_remote_prefix() -> None:
    assert check.price_file_path("HBL", _manifest()) == (
        "company/prices/normalized/ticker=HBL/prices.parquet"
    )


def test_committed_manifest_defines_hf_path_and_pinned_revision() -> None:
    manifest = check.load_price_manifest()

    assert check.price_file_path("HBL", manifest) == (
        "company/prices/normalized/ticker=HBL/prices.parquet"
    )
    assert manifest["revision"]


def test_latest_close_is_pinned_point_in_time_and_decimal_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parquet = tmp_path / "HBL.parquet"
    write_price_parquet(
        [
            _record("HBL", date(2024, 6, 1), "10.005"),
            _record("HBL", date(2024, 6, 4), "999.99"),
        ],
        parquet,
    )
    calls: list[tuple[str, str | None]] = []

    def download(path: str, *, revision: str | None = None) -> Path:
        calls.append((path, revision))
        return parquet

    monkeypatch.setattr(check.common, "hf_download", download)
    quotes: dict[str, check.PriceQuote] = {}
    close = check.latest_close_pkr("HBL", AS_OF, _manifest(), REVISION, quotes)

    assert close == Decimal("10.01")
    assert quotes["HBL"].trade_date == date(2024, 6, 1)
    assert calls == [
        ("company/prices/normalized/ticker=HBL/prices.parquet", REVISION)
    ]


def test_missing_hf_file_names_ticker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(check.common, "hf_download", lambda *_args, **_kwargs: None)
    with pytest.raises(check.RebalanceCheckError, match="missing.*HBL"):
        check.load_price_quote("HBL", AS_OF, _manifest(), REVISION)


def test_hf_auth_or_download_error_names_ticker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("HF_TOKEN is not set")

    monkeypatch.setattr(check.common, "hf_download", fail)
    with pytest.raises(check.RebalanceCheckError, match="HBL.*HF_TOKEN"):
        check.load_price_quote("HBL", AS_OF, _manifest(), REVISION)


def test_rebalance_check_uses_prices_and_never_calls_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _manifest(tuple(check.load_universe().tickers()))
    monkeypatch.setattr(check, "load_price_manifest", lambda: manifest)

    def quote(ticker: str, _as_of: date, _manifest: dict[str, object], _revision: str):
        return check.PriceQuote(
            ticker=ticker,
            close_pkr=Decimal("20.00"),
            trade_date=date(2024, 5, 31),
            remote_path=f"company/prices/normalized/ticker={ticker}/prices.parquet",
        )

    monkeypatch.setattr(check, "load_price_quote", quote)
    output, revision, quotes, model = check.run_check(AS_OF)

    assert revision == REVISION
    assert model.calls == 0
    assert {item[0] for item in check.SYNTHETIC_HOLDINGS} <= set(quotes)
    assert [item[3] for item in check.SYNTHETIC_HOLDINGS] == [True, False]
    assert {action.ticker for action in output.holding_actions} >= {"HBL", "UBL"}
    assert next(line for line in output.allocations if line.ticker == "CASH").amount_pkr > 0
    assert any(entry.step == "target_prices" for entry in output.audit_trail)
    assert "prices unadjusted" in " ".join(output.warnings)


def test_main_prints_existing_and_new_target_prices_from_mocked_hf(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tickers = tuple(check.load_universe().tickers())
    manifest = _manifest(tickers)
    monkeypatch.setattr(check, "load_price_manifest", lambda: manifest)
    parquet_by_ticker: dict[str, Path] = {}
    for ticker in tickers:
        parquet = tmp_path / f"{ticker}.parquet"
        write_price_parquet(
            [_record(ticker, date(2024, 5, 31), "20.00")],
            parquet,
        )
        parquet_by_ticker[ticker] = parquet

    downloads: list[tuple[str, str | None]] = []

    def download(remote_path: str, *, revision: str | None = None) -> Path:
        ticker = remote_path.split("ticker=", 1)[1].split("/", 1)[0]
        downloads.append((ticker, revision))
        return parquet_by_ticker[ticker]

    monkeypatch.setattr(check.common, "hf_download", download)
    assert check.main(
        ["--as-of", AS_OF.isoformat(), "--revision", REVISION]
    ) == 0
    printed = capsys.readouterr().out
    existing_section = printed.split("Existing holdings:", 1)[1].split(
        "New target tickers:", 1
    )[0]
    target_section = printed.split("New target tickers:", 1)[1].split(
        "Holding actions:", 1
    )[0]

    assert f"HF revision: {REVISION}" in printed
    assert "HBL:" in existing_section and "UBL:" in existing_section
    assert "trade_date=2024-05-31" in existing_section
    assert "MEBL:" in target_section
    assert "trade_date=2024-05-31" in target_section
    assert "HBL:" not in target_section and "UBL:" not in target_section
    assert downloads and all(revision == REVISION for _, revision in downloads)
