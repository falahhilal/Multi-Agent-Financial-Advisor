from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.orchestration.state import MarketAgentView
from app.rag.retrievers import RetrievalResult
from app.schemas.common import SourceCitation
from app.schemas.macro import MacroIndicator
from scripts import run_pipeline_demo as demo

AS_OF = date(2024, 6, 3)
AS_OF_UTC = datetime(2024, 6, 3, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def _indicators_and_citations(
    keys: tuple[str, ...] | None = None,
) -> tuple[list[MacroIndicator], list[SourceCitation]]:
    selected_keys = demo.MACRO_SERIES_KEYS if keys is None else keys
    indicators = []
    citations = []
    for index, key in enumerate(selected_keys):
        source_id = f"source:{key}"
        indicators.append(
            MacroIndicator(
                indicator_name=f"Indicator {index}",
                value=Decimal(index + 1),
                unit="Percent",
                dataset="synthetic",
                series_key=key,
                observation_date=date(2024, 5, 31),
                published_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
                source_citation_id=source_id,
            )
        )
        citations.append(
            SourceCitation(
                source_id=source_id,
                source_name="synthetic",
                retrieved_at=NOW,
                published_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
            )
        )
    return indicators, citations


class FakeRetriever:
    def __init__(self, result: RetrievalResult | None = None) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.result = result or RetrievalResult(
            namespace="macro_sbp",
            as_of=AS_OF,
            passages=[],
            citations=[],
            scores=[],
        )

    def retrieve(self, *args: object, **kwargs: object) -> RetrievalResult:
        self.calls.append((*args, kwargs))
        return self.result


def test_selected_indicators_citations_and_retrieval_build_macro_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indicators, citations = _indicators_and_citations()
    loader_calls: list[tuple[datetime, Path]] = []

    def load(as_of: datetime, *, data_root: Path):
        loader_calls.append((as_of, data_root))
        return indicators, citations

    monkeypatch.setattr(demo, "load_macro_indicators", load)
    retriever = FakeRetriever()

    result = demo.build_demo_macro_input(
        MarketAgentView(as_of_date=AS_OF), retriever, NOW
    )

    assert result.as_of == AS_OF_UTC
    assert [indicator.series_key for indicator in result.indicators] == list(
        demo.MACRO_SERIES_KEYS
    )
    assert {
        indicator.source_citation_id for indicator in result.indicators
    } == {citation.source_id for citation in result.source_citations}
    assert loader_calls == [(AS_OF_UTC, demo.BACKEND.parent / "data" / "macro")]
    assert retriever.calls == [
        (
            demo.MACRO_QUERY,
            {
                "k": 3,
                "as_of": AS_OF,
                "retrieved_at": NOW,
            },
        )
    ]


def test_missing_shortlist_key_raises_clearly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_key = demo.MACRO_SERIES_KEYS[-1]
    indicators, citations = _indicators_and_citations(demo.MACRO_SERIES_KEYS[:-1])
    monkeypatch.setattr(
        demo, "load_macro_indicators", lambda *_args, **_kwargs: (indicators, citations)
    )

    with pytest.raises(ValueError, match=missing_key):
        demo.build_demo_macro_input(
            MarketAgentView(as_of_date=AS_OF), FakeRetriever(), NOW
        )


def test_missing_indicator_citation_raises_clearly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    indicators, citations = _indicators_and_citations()
    citations.pop()
    monkeypatch.setattr(
        demo, "load_macro_indicators", lambda *_args, **_kwargs: (indicators, citations)
    )

    with pytest.raises(ValueError, match=demo.MACRO_SERIES_KEYS[-1]):
        demo.build_demo_macro_input(
            MarketAgentView(as_of_date=AS_OF), FakeRetriever(), NOW
        )


def test_groq_preflight_stops_before_news_download(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)

    def unexpected_download(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("news download must not run before Groq preflight")

    monkeypatch.setattr(demo.news, "download_news_tags", unexpected_download)

    assert demo.main(["--as-of", AS_OF.isoformat()]) == 2
    assert "GROQ_API_KEY, GROQ_MODEL" in capsys.readouterr().err


def test_pipeline_uses_real_agent_run_callables_and_prompt_versions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "fake-key")
    monkeypatch.setenv("GROQ_MODEL", "fake-model")

    class FakeAgent:
        def run(self, *_args: object, **_kwargs: object) -> None:
            return None

    macro = FakeAgent()
    constructor = FakeAgent()
    sector = FakeAgent()
    debate = FakeAgent()
    monkeypatch.setattr(
        demo.macro_agent.MacroAgent,
        "from_groq_env",
        classmethod(lambda _cls: macro),
    )
    monkeypatch.setattr(
        demo.portfolio_constructor.PortfolioConstructor,
        "from_groq_env",
        classmethod(lambda _cls: constructor),
    )
    monkeypatch.setattr(
        demo.SectorAnalysisAgent,
        "from_groq_env",
        classmethod(lambda _cls: sector),
    )
    monkeypatch.setattr(
        demo.debate_agent.DebateAgent,
        "from_groq_env",
        classmethod(lambda _cls: debate),
    )
    monkeypatch.setattr(demo, "VectorStore", lambda: object())
    monkeypatch.setattr(demo, "SentenceTransformerProvider", lambda: SimpleNamespace(name="fake-embed"))
    monkeypatch.setattr(demo, "Retriever", lambda *_args: FakeRetriever())
    monkeypatch.setattr(demo.news, "download_news_tags", lambda *_args: Path("tags.json"))
    monkeypatch.setattr(demo.news, "read_news_tags", lambda _path: [])
    monkeypatch.setattr(demo.news, "universe_ticker_sectors", lambda _path: {})
    monkeypatch.setattr(
        demo.news,
        "news_evidence",
        lambda *_args, **_kwargs: SimpleNamespace(counts={}, items=[], citations=[]),
    )

    captured = {}

    def fake_run_pipeline(pipeline, _as_of, *, on_event):
        captured["pipeline"] = pipeline
        return SimpleNamespace(
            status="succeeded",
            metadata=SimpleNamespace(run_id="fake-run"),
            error=None,
            failed_step=None,
            risk_profile=None,
            sector=None,
            debate=None,
        )

    monkeypatch.setattr(demo, "run_pipeline", fake_run_pipeline)

    assert demo.main(["--as-of", AS_OF.isoformat()]) == 0
    pipeline = captured["pipeline"]
    assert pipeline.market.macro == macro.run
    assert pipeline.constructor.run == constructor.run
    assert pipeline.component_versions["macro"] == "macro_v1"
    assert pipeline.component_versions["portfolio_constructor"] == (
        "portfolio_constructor_v1"
    )
