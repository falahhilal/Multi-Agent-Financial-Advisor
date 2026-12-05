"""Production composition for the first working recommendation API path.

This composes the existing agents and point-in-time data loaders. The first
API milestone intentionally supports new portfolios only; rebalance remains
an explicit 501 until its full request-to-price-to-constructor path is tested.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from dotenv import load_dotenv

from app.agents import debate as debate_agent
from app.agents import macro as macro_agent
from app.agents import portfolio_constructor
from app.agents import risk_profiler
from app.agents.macro import build_macro_input
from app.agents.sector import SectorAnalysisAgent
from app.data import news
from app.data.macro_indicators import load_macro_indicators
from app.orchestration import investor
from app.orchestration.state import (
    ConstructorStep,
    MarketAgentView,
    MarketSteps,
    Pipeline,
)
from app.rag.embeddings.sentence import SentenceTransformerProvider
from app.rag.retrievers import Retriever
from app.rag.store import VectorStore
from app.schemas.common import SourceCitation
from app.schemas.macro import MacroAgentInput
from app.schemas.portfolio import PortfolioBuildContext
from app.schemas.sector import CompanySnapshot, SectorAgentInput

if TYPE_CHECKING:
    from app.api.schemas import QuestionnaireRequest

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
UNIVERSE_PATH = BACKEND_DIR / "universe" / "psx_v1.yaml"
MACRO_DATA_ROOT = REPO_ROOT / "data" / "macro"

MACRO_SERIES_KEYS = (
    "TS_GP_PT_CPI_M.P00011516",
    "TS_GP_PT_CPI_M.P00461516",
    "TS_GP_PT_CPI_M.P00121516",
    "TS_GP_BAM_SIRTBIL_AH.TB0010",
    "TS_GP_ES_FADERPKR_M.XRDAVG0220",
    "TS_GP_EXT_PAKRES_M.Z00020",
    "TS_GP_BAM_M2_W.M000500",
    "TS_GP_BAM_M2_W.M000480",
    "pinksheet_crude_brent",
    "EFFR",
    "BC_10YEAR",
    "JRXWTFB_N.B",
)
MACRO_QUERY = (
    "Pakistan macroeconomic conditions: SBP monetary policy decisions and "
    "MPC minutes; inflation and CPI; T-bill yields; PKR exchange rates; "
    "foreign exchange reserves; money supply; Brent oil; and US interest "
    "rates and dollar conditions."
)
MACRO_RETRIEVAL_K = 3
NEWS_PER_SECTOR = 2


def _build_macro_input(
    view: MarketAgentView,
    retriever: Retriever,
    retrieved_at: datetime,
) -> MacroAgentInput:
    """Build a strictly point-in-time Macro input from local data and RAG."""
    as_of = datetime.combine(
        view.as_of_date, time.min, tzinfo=timezone.utc
    )
    indicators, citations = load_macro_indicators(
        as_of, data_root=MACRO_DATA_ROOT
    )
    by_key = {item.series_key: item for item in indicators}
    missing = [key for key in MACRO_SERIES_KEYS if key not in by_key]
    if missing:
        raise ValueError(
            "Required macro indicator series missing as of "
            f"{view.as_of_date}: {', '.join(missing)}"
        )

    selected = [by_key[key] for key in MACRO_SERIES_KEYS]
    citations_by_id = {item.source_id: item for item in citations}
    selected_citations = []
    for indicator in selected:
        citation = citations_by_id.get(indicator.source_citation_id)
        if citation is None:
            raise ValueError(
                "Missing source citation for macro indicator "
                f"{indicator.series_key}: {indicator.source_citation_id}"
            )
        selected_citations.append(citation)

    retrieval = retriever.retrieve(
        MACRO_QUERY,
        k=MACRO_RETRIEVAL_K,
        as_of=view.as_of_date,
        retrieved_at=retrieved_at,
    )
    return build_macro_input(
        as_of,
        selected,
        retrieval,
        indicator_citations=selected_citations,
    )


def build_pipeline(
    as_of_date: date,
    questionnaire: QuestionnaireRequest,
) -> Pipeline:
    """Build a real new-portfolio pipeline for one validated API request.

    Requires GROQ_API_KEY, GROQ_MODEL, HF_TOKEN, local macro Parquet data,
    and a built ``macro_sbp`` Chroma namespace. Rebalance is deliberately
    rejected here too, even though the HTTP route currently rejects it first.
    """
    if questionnaire.portfolio_mode != "new":
        raise ValueError(
            "The API composition currently supports new portfolios only; "
            "rebalance remains unwired."
        )

    # The project's .env is at the repository root, not backend/.env.
    load_dotenv(REPO_ROOT / ".env")
    now = datetime.now(timezone.utc)

    macro_agent_instance = macro_agent.MacroAgent.from_groq_env()
    sector_agent = SectorAnalysisAgent.from_groq_env()
    debate = debate_agent.DebateAgent.from_groq_env()
    constructor = portfolio_constructor.PortfolioConstructor.from_groq_env()

    embedding_provider = SentenceTransformerProvider()
    retriever = Retriever(
        VectorStore(), "macro_sbp", embedding_provider
    )

    tags_revision = os.getenv("NEWS_TAGS_REVISION") or None
    tags_file = news.download_news_tags(tags_revision)
    ticker_sectors = news.universe_ticker_sectors(UNIVERSE_PATH)
    evidence = news.news_evidence(
        news.read_news_tags(tags_file),
        as_of_date,
        retrieved_at=now,
        ticker_sectors=ticker_sectors,
        per_sector=NEWS_PER_SECTOR,
    )

    universe_data: Any = yaml.safe_load(
        UNIVERSE_PATH.read_text(encoding="utf-8")
    )
    universe_citation = SourceCitation(
        source_id="universe-psx_v1",
        source_name="PSX universe file psx_v1 (company list only)",
        retrieved_at=now,
    )

    def macro_input(view: MarketAgentView) -> MacroAgentInput:
        return _build_macro_input(view, retriever, now)

    def sector_input(view: MarketAgentView) -> SectorAgentInput:
        # Mirrors the existing verified pipeline demo: company prices and
        # fundamentals are not represented as present when they are not
        # yet wired into this adapter. News evidence remains point-in-time.
        companies = [
            CompanySnapshot(
                ticker=company["ticker"],
                company_name=company["name"],
                sector=company["sector"],
                source_citation_ids=[universe_citation.source_id],
            )
            for company in universe_data["companies"]
        ]
        return SectorAgentInput(
            as_of_date=view.as_of_date,
            companies=companies,
            news_sentiment=evidence.items,
            source_citations=[
                universe_citation,
                *evidence.citations,
            ],
        )

    def build_context(
        investor_questionnaire,
    ) -> PortfolioBuildContext:
        return PortfolioBuildContext(
            as_of_date=as_of_date,
            portfolio_mode=investor_questionnaire.portfolio_mode,
            investable_capital_pkr=(
                investor_questionnaire.investable_capital_pkr
            ),
        )

    investor_steps = investor.seal_request(
        questionnaire.model_dump(mode="python"),
        build_context,
    )

    model_name = os.getenv("GROQ_MODEL", "unspecified")
    return Pipeline(
        investor=investor_steps,
        market=MarketSteps(
            macro_input=macro_input,
            sector_input=sector_input,
            macro=macro_agent_instance.run,
            sector=sector_agent.run,
            debate=debate.run,
        ),
        constructor=ConstructorStep(run=constructor.run),
        component_versions={
            "risk_rules": risk_profiler.RULES_VERSION,
            "debate_prompt": debate_agent.PROMPT_VERSION,
            "macro_prompt": macro_agent.PROMPT_VERSION,
            "portfolio_constructor": portfolio_constructor.PROMPT_VERSION,
            "model": f"groq:{model_name}",
            "news_tags": (
                f"{news.TAGS_PATH}@{tags_revision or 'main'}"
            ),
            "embedding_provider": embedding_provider.name,
            "config": "api_new_portfolio_v1",
        },
    )
