import logging
from datetime import UTC, date, datetime
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
from app.agents.macro import build_macro_input
from app.data.macro_indicators import load_macro_indicators
from app.rag.retrievers import RetrievalResult
from app.schemas.macro import MacroAgentInput


AS_OF = datetime(2024, 6, 3, 12, tzinfo=UTC)


def _write_parquet(root, folder: str, rows: list[dict[str, object]]) -> None:
    path = root / folder / "processed" / f"{folder}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def _fx_row(
    *,
    key: str,
    published: datetime,
    observed: date,
    value: float | None = 1.0,
    unit: str | None = "Percent",
    fetched: datetime = datetime(2024, 6, 4, tzinfo=UTC),
) -> dict[str, object]:
    return {
        "series_key": key,
        "series_name": f"Series {key}",
        "observation_date": observed,
        "value": value,
        "unit": unit,
        "dataset_name": "test_fx",
        "published_at": published,
        "fetched_at": fetched,
    }


def test_filters_selects_latest_skips_nulls_and_builds_valid_input(tmp_path, caplog) -> None:
    caplog.set_level(logging.INFO)
    _write_parquet(
        tmp_path,
        "fx",
        [
            _fx_row(
                key="SERIES_A",
                published=datetime(2024, 5, 1, tzinfo=UTC),
                observed=date(2024, 4, 1),
                value=0.2,
            ),
            _fx_row(
                key="SERIES_A",
                published=datetime(2024, 6, 2, tzinfo=UTC),
                observed=date(2024, 5, 1),
                value=0.1,
            ),
            _fx_row(
                key="SERIES_A",
                published=datetime(2024, 6, 4, tzinfo=UTC),
                observed=date(2024, 6, 1),
                value=0.9,
            ),
            _fx_row(
                key="SERIES_NULL_UNIT",
                published=datetime(2024, 6, 1, tzinfo=UTC),
                observed=date(2024, 5, 1),
                unit=None,
            ),
            _fx_row(
                key="SERIES_NULL_VALUE",
                published=datetime(2024, 6, 1, tzinfo=UTC),
                observed=date(2024, 5, 1),
                value=None,
            ),
        ],
    )

    indicators, citations = load_macro_indicators(AS_OF, data_root=tmp_path)

    assert len(indicators) == 1
    indicator = indicators[0]
    assert indicator.series_key == "SERIES_A"
    assert indicator.observation_date == date(2024, 5, 1)
    assert indicator.value == Decimal("0.1")
    assert indicator.published_at == datetime(2024, 6, 2, tzinfo=UTC)
    assert len(citations) == 1
    assert citations[0].source_id == indicator.source_citation_id
    assert citations[0].source_name == "test_fx"
    assert citations[0].retrieved_at == datetime(2024, 6, 4, tzinfo=UTC)
    assert citations[0].published_at == indicator.published_at

    retrieval = RetrievalResult(
        namespace="macro",
        as_of=AS_OF.date(),
        passages=[],
        citations=[],
        scores=[],
    )
    macro_input = build_macro_input(
        AS_OF,
        indicators,
        retrieval,
        indicator_citations=citations,
    )
    assert isinstance(macro_input, MacroAgentInput)
    assert macro_input.indicators[0].source_citation_id == macro_input.source_citations[0].source_id
    assert "skipped_null_unit: 1" in caplog.text
    assert "skipped_null_value: 1" in caplog.text


def test_brent_month_is_first_day_and_us_dataset_is_folder_name(tmp_path) -> None:
    _write_parquet(
        tmp_path,
        "brent",
        [
            {
                "series_key": "BRENT",
                "series_name": "Brent crude",
                "observation_month": date(2024, 2, 15),
                "value": 80.0,
                "unit": "USD/bbl",
                "published_at": datetime(2024, 3, 10, tzinfo=UTC),
                "retrieved_at": datetime(2024, 3, 11, tzinfo=UTC),
            }
        ],
    )
    _write_parquet(
        tmp_path,
        "us_effr",
        [
            {
                "series_key": "EFFR",
                "series_name": "Effective federal funds rate",
                "observation_date": date(2024, 5, 1),
                "value": 5.33,
                "unit": "Percent",
                "published_at": datetime(2024, 5, 2, tzinfo=UTC),
                "fetched_at": datetime(2024, 6, 4, tzinfo=UTC),
            }
        ],
    )

    indicators, citations = load_macro_indicators(AS_OF, data_root=tmp_path)

    by_series = {indicator.series_key: indicator for indicator in indicators}
    assert by_series["BRENT"].observation_date == date(2024, 2, 1)
    assert by_series["BRENT"].dataset == "brent"
    assert by_series["EFFR"].dataset == "us_effr"
    citation_by_id = {citation.source_id: citation for citation in citations}
    assert citation_by_id[by_series["BRENT"].source_citation_id].retrieved_at == datetime(
        2024, 3, 11, tzinfo=UTC
    )


def test_order_is_deterministic_by_dataset_then_series(tmp_path) -> None:
    _write_parquet(
        tmp_path,
        "fx",
        [
            _fx_row(
                key="Z_KEY",
                published=datetime(2024, 6, 1, tzinfo=UTC),
                observed=date(2024, 5, 1),
            ),
            _fx_row(
                key="A_KEY",
                published=datetime(2024, 6, 1, tzinfo=UTC),
                observed=date(2024, 5, 1),
            ),
        ],
    )
    rows = pq.read_table(tmp_path / "fx" / "processed" / "fx.parquet").to_pylist()
    rows[0]["dataset_name"] = "z_dataset"
    rows[1]["dataset_name"] = "a_dataset"
    pq.write_table(pa.Table.from_pylist(rows), tmp_path / "fx" / "processed" / "fx.parquet")

    first, _ = load_macro_indicators(AS_OF, data_root=tmp_path)
    second, _ = load_macro_indicators(AS_OF, data_root=tmp_path)

    assert [(item.dataset, item.series_key) for item in first] == [
        ("a_dataset", "A_KEY"),
        ("z_dataset", "Z_KEY"),
    ]
    assert first == second


def test_missing_files_are_logged_and_do_not_raise(tmp_path, caplog) -> None:
    caplog.set_level(logging.INFO)
    indicators, citations = load_macro_indicators(AS_OF, data_root=tmp_path)

    assert indicators == []
    assert citations == []
    assert "files_missing: 9" in caplog.text
