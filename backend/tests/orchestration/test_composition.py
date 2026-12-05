
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api.schemas import QuestionnaireRequest
from app.orchestration import composition
from app.orchestration.state import (
    ConstructorStep,
    InvestorSteps,
    MarketSteps,
    Pipeline,
)


AS_OF = date(2024, 6, 3)


def make_questionnaire(mode: str = "new") -> QuestionnaireRequest:
    return QuestionnaireRequest.model_validate({
        "risk_tolerance": "medium",
        "time_horizon": "long",
        "investment_goal": "balanced_growth",
        "investment_experience": "intermediate",
        "maximum_acceptable_loss_pct": "15",
        "liquidity_need": "medium",
        "portfolio_mode": mode,
        "investable_capital_pkr": "500000",
        "existing_holdings": [],
        "reaction_to_20pct_loss": "hold",
    })


def install_mocks(monkeypatch):
    calls = {}

    class FakeAgent:
        def __init__(self, name):
            self.name = name

        def run(self, value):
            return value

    monkeypatch.setattr(
        composition.macro_agent.MacroAgent,
        "from_groq_env",
        lambda: FakeAgent("macro"),
    )
    monkeypatch.setattr(
        composition.SectorAnalysisAgent,
        "from_groq_env",
        lambda: FakeAgent("sector"),
    )
    monkeypatch.setattr(
        composition.debate_agent.DebateAgent,
        "from_groq_env",
        lambda: FakeAgent("debate"),
    )
    monkeypatch.setattr(
        composition.portfolio_constructor.PortfolioConstructor,
        "from_groq_env",
        lambda: FakeAgent("constructor"),
    )

    class FakeEmbedding:
        name = "fake-embedding"

    class FakeRetriever:
        def retrieve(self, *args, **kwargs):
            calls["retrieval"] = (args, kwargs)
            return SimpleNamespace(passages=[])

    monkeypatch.setattr(
        composition,
        "SentenceTransformerProvider",
        FakeEmbedding,
    )
    monkeypatch.setattr(
        composition,
        "Retriever",
        lambda *args, **kwargs: FakeRetriever(),
    )
    monkeypatch.setattr(
        composition,
        "VectorStore",
        lambda: object(),
    )

    monkeypatch.setattr(
        composition.news,
        "download_news_tags",
        lambda revision: Path("fake-tags.parquet"),
    )
    monkeypatch.setattr(
        composition.news,
        "read_news_tags",
        lambda path: [],
    )
    monkeypatch.setattr(
        composition.news,
        "universe_ticker_sectors",
        lambda path: {"HBL": "Commercial Banks"},
    )

    fake_news = SimpleNamespace(items=[], citations=[])
    monkeypatch.setattr(
        composition.news,
        "news_evidence",
        lambda *args, **kwargs: fake_news,
    )

    monkeypatch.setattr(
        composition.yaml,
        "safe_load",
        lambda content: {
            "companies": [
                {
                    "ticker": "HBL",
                    "name": "Habib Bank Limited",
                    "sector": "Commercial Banks",
                }
            ]
        },
    )

    calls["news"] = fake_news
    return calls


def test_build_pipeline_registers_all_pipeline_sections(monkeypatch):
    install_mocks(monkeypatch)

    pipeline = composition.build_pipeline(
        AS_OF,
        make_questionnaire(),
    )

    assert isinstance(pipeline, Pipeline)
    assert isinstance(pipeline.investor, InvestorSteps)
    assert isinstance(pipeline.market, MarketSteps)
    assert isinstance(pipeline.constructor, ConstructorStep)

    assert callable(pipeline.market.macro_input)
    assert callable(pipeline.market.sector_input)
    assert callable(pipeline.market.macro)
    assert callable(pipeline.market.sector)
    assert callable(pipeline.market.debate)
    assert callable(pipeline.constructor.run)


def test_build_pipeline_records_component_versions(monkeypatch):
    install_mocks(monkeypatch)
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    pipeline = composition.build_pipeline(
        AS_OF,
        make_questionnaire(),
    )

    assert pipeline.component_versions["model"] == (
        "groq:openai/gpt-oss-120b"
    )
    assert pipeline.component_versions["config"] == (
        "api_new_portfolio_v1"
    )
    assert pipeline.component_versions["embedding_provider"] == (
        "fake-embedding"
    )


def test_build_pipeline_rejects_rebalance_before_initializing_agents(
    monkeypatch,
):
    def unexpected_call():
        pytest.fail("Agent initialization should not happen for rebalance")

    monkeypatch.setattr(
        composition.macro_agent.MacroAgent,
        "from_groq_env",
        unexpected_call,
    )

    data = make_questionnaire().model_dump(mode="python")
    data["portfolio_mode"] = "rebalance"
    data["existing_holdings"] = [
        {
            "ticker": "HBL",
            "quantity": Decimal("100"),
            "average_purchase_price_pkr": Decimal("250"),
            "must_keep": False,
        }
    ]
    questionnaire = QuestionnaireRequest.model_validate(data)

    with pytest.raises(ValueError, match="new portfolios only"):
        composition.build_pipeline(AS_OF, questionnaire)

def test_sector_input_uses_universe_company_and_news_evidence(monkeypatch):
    install_mocks(monkeypatch)

    pipeline = composition.build_pipeline(
        AS_OF,
        make_questionnaire(),
    )

    view = composition.MarketAgentView(as_of_date=AS_OF)
    sector_input = pipeline.market.sector_input(view)

    assert len(sector_input.companies) == 1
    assert sector_input.companies[0].ticker == "HBL"
    assert sector_input.companies[0].closing_price is None
    assert sector_input.companies[0].pe_ratio is None

    assert sector_input.as_of_date == AS_OF
    assert sector_input.source_citations[0].source_id == "universe-psx_v1"


def test_build_context_preserves_investment_capital(monkeypatch):
    install_mocks(monkeypatch)

    pipeline = composition.build_pipeline(
        AS_OF,
        make_questionnaire(),
    )

    context = pipeline.investor.build_context()

    assert context.as_of_date == AS_OF
    assert context.portfolio_mode == "new"
    assert context.investable_capital_pkr == Decimal("500000")
