import json
from datetime import date, datetime, timezone
from decimal import Decimal
import pytest

from app.agents.sector import (
    SECTORS,
    SectorAgentError,
    SectorAnalysisAgent,
    SectorAnalysisDraft,
    DraftMarketView,
    DraftSectorView,
    DraftOverallStockView,
)
from app.schemas.market_view import (
    MarketView,
    OverallStockView,
    SectorMarketView,
)
from app.schemas.sector import (
    CompanySnapshot,
    NewsSentimentItem,
    SectorAgentInput,
)
from app.schemas.common import SourceCitation


AS_OF = date(2026, 11, 28)
AS_OF_DATETIME = datetime(
    2026, 11, 28, 10, 0, tzinfo=timezone.utc
)


def make_citation(source_id: str) -> SourceCitation:
    return SourceCitation(
        source_id=source_id,
        source_name=f"Synthetic test source {source_id}",
        url="https://example.com/synthetic-test",
        published_at=AS_OF_DATETIME,
        retrieved_at=AS_OF_DATETIME,
    )


def make_input() -> SectorAgentInput:
    tickers = [
        "BANK1",
        "OIL1",
        "CEMENT1",
        "FERT1",
        "TECH1",
        "TEXTILE1",
    ]

    companies = []
    citations = []

    for index, sector in enumerate(SECTORS):
        source_id = f"src-{index + 1}"
        citations.append(make_citation(source_id))

        companies.append(
            CompanySnapshot(
                ticker=tickers[index],
                company_name=f"Synthetic Company {index + 1}",
                sector=sector,
                closing_price=Decimal("100.00"),
                price_as_of_date=AS_OF,
                price_change_pct=Decimal("1.25"),
                price_change_period="1d",
                pe_ratio=Decimal("12.5"),
                earnings_growth_pct=Decimal("8.0"),
                source_citation_ids=[source_id],
            )
        )

    citations.append(make_citation("src-news"))

    news = [
        NewsSentimentItem(
            news_id="news-cement-1",
            headline="Synthetic cement industry headline",
            published_at=AS_OF,
            sentiment_label="positive",
            sentiment_score=Decimal("0.65"),
            related_tickers=["CEMENT1"],
            related_sectors=["Cement"],
            source_citation_id="src-news",
        ),
        NewsSentimentItem(
            news_id="news-unlinked-1",
            headline="Unrelated synthetic headline",
            published_at=AS_OF,
            sentiment_label="positive",
            sentiment_score=Decimal("0.90"),
            related_tickers=[],
            related_sectors=[],
            source_citation_id="src-news",
        ),
    ]

    return SectorAgentInput(
        as_of_date=AS_OF,
        companies=companies,
        news_sentiment=news,
        source_citations=citations,
    )


def make_draft(
    citation_overrides: dict[str, str] | None = None,
) -> SectorAnalysisDraft:
    citation_overrides = citation_overrides or {}

    sector_views = []

    for index, sector in enumerate(SECTORS):
        source_id = citation_overrides.get(
            sector,
            f"src-{index + 1}",
        )

        sector_views.append(
            DraftSectorView(
                sector=sector,
                stance="neutral",
                confidence_score=0.70,
                source_citation_ids=[source_id],
            )
        )

    return SectorAnalysisDraft(
        market_view=DraftMarketView(
            sector_views=sector_views,
            overall_stock_view=DraftOverallStockView(
                view="hold",
                confidence_score=0.70,
                source_citation_ids=[
                    f"src-{index + 1}" for index in range(6)
                ],
            ),
        ),
        sentiment_summary=(
            "Synthetic test evidence indicates mixed sector sentiment."
        ),
        confidence_score=Decimal("0.70"),
    )


class FakeRunnable:
    def __init__(self, response: SectorAnalysisDraft):
        self.response = response
        self.messages = None

    def invoke(self, messages):
        self.messages = messages
        return self.response


class FakeModel:
    def __init__(self, response: SectorAnalysisDraft):
        self.runnable = FakeRunnable(response)

    def with_structured_output(self, schema):
        assert schema is SectorAnalysisDraft
        return self.runnable


def test_sector_agent_returns_valid_output():
    model = FakeModel(make_draft())
    agent = SectorAnalysisAgent(model)

    result = agent.run(make_input())

    assert result.status == "success"
    assert result.as_of_date == AS_OF
    assert len(result.market_view.sector_views) == 6
    assert result.sentiment_summary.startswith("Synthetic")
    assert len(result.source_citations) == 6

def test_sector_agent_allows_overall_view_to_use_supplied_news_citation():
    draft = make_draft()

    draft.market_view.overall_stock_view.source_citation_ids.append(
        "src-news"
    )

    agent = SectorAnalysisAgent(FakeModel(draft))

    result = agent.run(make_input())

    assert result.status == "success"

    overall_ids = set(
        result.market_view.overall_stock_view.source_citation_ids
    )

    assert "src-news" in overall_ids

    output_source_ids = {
        citation.source_id
        for citation in result.source_citations
    }

    assert "src-news" in output_source_ids

def test_sector_agent_rejects_unknown_overall_citation():
    draft = make_draft()

    draft.market_view.overall_stock_view.source_citation_ids.append(
        "news-fake-123"
    )

    agent = SectorAnalysisAgent(FakeModel(draft))

    with pytest.raises(
        SectorAgentError,
        match="Overall market view used citations",
    ):
        agent.run(make_input())

def test_sector_agent_does_not_receive_investor_profile():
    model = FakeModel(make_draft())
    agent = SectorAnalysisAgent(model)

    agent.run(make_input())

    human_message = model.runnable.messages[1][1]
    payload = json.loads(human_message)

    assert "risk_constraints" not in payload
    assert "questionnaire" not in payload
    assert "investable_capital_pkr" not in human_message
    assert "existing_holdings" not in payload


def test_sector_agent_omits_undated_fundamentals():
    model = FakeModel(make_draft())
    agent = SectorAnalysisAgent(model)

    agent.run(make_input())

    human_message = model.runnable.messages[1][1]
    payload = json.loads(human_message)

    first_company = payload["sectors"][0]["companies"][0]

    assert "pe_ratio" not in first_company
    assert "earnings_growth_pct" not in first_company


def test_sector_agent_excludes_unlinked_news():
    model = FakeModel(make_draft())
    agent = SectorAnalysisAgent(model)

    result = agent.run(make_input())

    human_message = model.runnable.messages[1][1]
    payload = json.loads(human_message)

    cement = next(
        item
        for item in payload["sectors"]
        if item["sector"] == "Cement"
    )

    news_ids = [
        item["news_id"]
        for item in cement["news_sentiment"]
    ]

    assert "news-cement-1" in news_ids
    assert "news-unlinked-1" not in news_ids
    assert any("excluded" in warning for warning in result.warnings)


def test_sector_agent_rejects_missing_sector_evidence():
    agent = SectorAnalysisAgent(FakeModel(make_draft()))
    data = make_input().model_dump()

    data["companies"] = [
        company
        for company in data["companies"]
        if company["sector"] != "Textile"
    ]

    agent_input = SectorAgentInput.model_validate(data)

    with pytest.raises(SectorAgentError, match="Textile"):
        agent.run(agent_input)


def test_sector_agent_rejects_citation_from_another_sector():
    wrong_citations = {
        "Commercial Banks": "src-2",
    }
    agent = SectorAnalysisAgent(
        FakeModel(make_draft(wrong_citations))
    )

    with pytest.raises(SectorAgentError, match="unrelated"):
        agent.run(make_input())


def test_sector_agent_warns_about_unvalidated_finbert():
    agent = SectorAnalysisAgent(FakeModel(make_draft()))

    result = agent.run(make_input())

    assert any(
        "unvalidated proxy" in warning
        for warning in result.warnings
    )


def test_sector_agent_omits_price_without_observation_date():
    model = FakeModel(make_draft())
    agent = SectorAnalysisAgent(model)
    data = make_input().model_dump()

    data["companies"][0]["price_as_of_date"] = None
    data["companies"][0]["closing_price"] = Decimal("100.00")
    data["companies"][0]["price_change_pct"] = None
    data["companies"][0]["price_change_period"] = None

    agent_input = SectorAgentInput.model_validate(data)
    result = agent.run(agent_input)

    human_message = model.runnable.messages[1][1]
    payload = json.loads(human_message)

    first_company = payload["sectors"][0]["companies"][0]

    assert "closing_price" not in first_company
    assert any(
        "observation date" in warning
        for warning in result.warnings
    )