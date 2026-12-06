from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.agents.provider import invoke_provider
from app.schemas.common import (
    ConfidenceScore,
    ContractModel,
    NonEmptyString,
    SourceCitation,
)
from app.schemas.market_view import (
    MarketView,
    SectorName,
)
from app.schemas.sector import (
    SectorAgentInput,
    SectorAgentOutput,
)


SECTORS: tuple[SectorName, ...] = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)


SYSTEM_PROMPT = """
You are the Sector Analysis Agent for a research prototype focused on
Pakistan's Stock Exchange (PSX).

Your task is to analyse the supplied company snapshots and explicitly
linked financial-news sentiment, then produce:
- one stance for each of the six supplied PSX sectors;
- one overall view of the PSX stock market;
- a concise sentiment summary;
- confidence scores and source citation IDs.

Rules:
1. You are analysing the market, not an investor. You will not receive
   investor profiles, questionnaire answers, risk constraints or capital.
2. Use only the supplied evidence. Never invent prices, financial ratios,
   earnings, events, company facts, sources or citation IDs.
3. For each sector view, use only citation IDs listed in that sector's
   allowed_citation_ids field.
4. For the overall market view, use only source_id values listed in
   available_sources.
5. A news item's news_id identifies the article and is NOT a citation ID.
   When citing news, use its source_citation_id value exactly as supplied.
   Never construct, modify, prefix or derive citation IDs.
6. Do not infer that an unlinked news headline applies to a sector.
7. FinBERT sentiment is an unvalidated proxy for Pakistani financial news.
   Treat it as supporting context, not ground truth.
8. If evidence is weak, mixed or insufficient, prefer a neutral stance
   and a lower confidence score.
9. Do not calculate returns, volatility, valuations or other financial
   metrics. Do not make stock selections or portfolio allocations.
10. Do not expose private chain-of-thought. Return only the requested
    structured result and a concise, evidence-based summary.
Output structure (top-level fields):
- market_view: an object containing
    - sector_views: exactly six items, one per supplied sector, each with
      sector, stance, confidence_score, source_citation_ids
    - overall_stock_view: view, confidence_score, source_citation_ids
- sentiment_summary: a concise string
- confidence_score: a number between 0 and 1
- warnings: a list of strings (may be empty)
Put sector_views and overall_stock_view inside market_view, never at the top level.
"""

class DraftSectorView(ContractModel):
    sector: SectorName
    stance: Literal["overweight", "neutral", "underweight"]
    confidence_score: float = Field(ge=0, le=1)
    source_citation_ids: list[NonEmptyString] = Field(min_length=1)


class DraftOverallStockView(ContractModel):
    view: Literal["reduce", "hold", "increase"]
    confidence_score: float = Field(ge=0, le=1)
    source_citation_ids: list[NonEmptyString] = Field(min_length=1)


class DraftMarketView(ContractModel):
    schema_version: Literal["2.0"] = "2.0"
    universe_version: Literal["psx_v1"] = "psx_v1"
    sector_views: list[DraftSectorView] = Field(min_length=6, max_length=6)
    overall_stock_view: DraftOverallStockView


class SectorAnalysisDraft(ContractModel):
    """Groq-compatible structured response before contract validation."""

    market_view: DraftMarketView
    sentiment_summary: NonEmptyString
    confidence_score: float = Field(ge=0, le=1)
    warnings: list[str] = Field(default_factory=list)


class StructuredOutputRunnable(Protocol):
    def invoke(
        self,
        messages: Sequence[tuple[str, str]],
    ) -> object:
        ...


class StructuredChatModel(Protocol):
    def with_structured_output(
        self,
        schema: type[BaseModel],
    ) -> StructuredOutputRunnable:
        ...


class SectorAgentError(RuntimeError):
    """Raised when sector analysis cannot be completed safely."""


class SectorAnalysisAgent:
    """Profile-blind Sector Analysis Agent.

    The model is injected so the agent can be tested offline and can use
    different LLM providers without changing its analysis logic.
    """

    def __init__(self, model: StructuredChatModel) -> None:
        self._model = model.with_structured_output(SectorAnalysisDraft)

    @classmethod
    def from_groq_env(cls) -> SectorAnalysisAgent:
        """Build the agent using Groq's OpenAI-compatible API.

        Requires GROQ_API_KEY and GROQ_MODEL in the environment.
        """
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI

        load_dotenv()

        api_key = os.getenv("GROQ_API_KEY")
        model_name = os.getenv("GROQ_MODEL")

        if not api_key:
            raise SectorAgentError("GROQ_API_KEY is not configured")

        if not model_name:
            raise SectorAgentError("GROQ_MODEL is not configured")

        chat_model = ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            temperature=0,
            timeout=60,
            max_retries=0,
            max_tokens=1200,
            reasoning_effort="low",
        )

        return cls(chat_model)

    def run(self, agent_input: SectorAgentInput) -> SectorAgentOutput:
        """Analyse supplied evidence and return the shared Sector contract."""
        evidence, allowed_by_sector, warnings = self._prepare_evidence(
            agent_input
        )

        try:
            response = invoke_provider(
                self._model,
                [
                    ("system", SYSTEM_PROMPT),
                    (
                        "human",
                        json.dumps(
                            evidence,
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                ],
            )
        except Exception as exc:
            print("SECTOR FAILED GENERATION:", getattr(exc, "body", None) or exc)
            raise

        try:
            draft = SectorAnalysisDraft.model_validate(response)
            market_view = MarketView.model_validate(
                draft.market_view.model_dump()
            )
        except Exception as exc:
            raise SectorAgentError(
                "The model returned an invalid Sector Analysis response"
            ) from exc

        referenced_ids: set[str] = set()

        for sector_view in market_view.sector_views:
            allowed_ids = allowed_by_sector[sector_view.sector]
            used_ids = set(sector_view.source_citation_ids)

            if not used_ids.issubset(allowed_ids):
                invalid_ids = used_ids - allowed_ids
                raise SectorAgentError(
                    f"Sector {sector_view.sector} used unrelated "
                    f"or unknown citations: {sorted(invalid_ids)}"
                )

            referenced_ids.update(used_ids)

        overall_ids = set(
            market_view.overall_stock_view.source_citation_ids
        )

        allowed_overall_ids = set().union(*allowed_by_sector.values())

        if not overall_ids.issubset(allowed_overall_ids):
            invalid_ids = overall_ids - allowed_overall_ids
            raise SectorAgentError(
                "Overall market view used citations not supplied in "
                f"the sector evidence: {sorted(invalid_ids)}"
            )

        referenced_ids.update(overall_ids)

        citations_by_id = {
            citation.source_id: citation
            for citation in agent_input.source_citations
        }

        output_citations = [
            citations_by_id[source_id]
            for source_id in sorted(referenced_ids)
        ]

        if not output_citations:
            raise SectorAgentError(
                "Sector analysis did not reference any source citations"
            )

        combined_warnings = list(
            dict.fromkeys([*warnings, *draft.warnings])
        )

        return SectorAgentOutput(
            status="success",
            as_of_date=agent_input.as_of_date,
            market_view=market_view,
            sentiment_summary=draft.sentiment_summary,
            confidence_score=draft.confidence_score,
            source_citations=output_citations,
            warnings=combined_warnings,
        )

    @staticmethod
    def _prepare_evidence(
        agent_input: SectorAgentInput,
    ) -> tuple[dict[str, object], dict[SectorName, set[str]], list[str]]:
        """Build a point-in-time, sector-linked evidence payload."""

        sector_data: dict[SectorName, dict[str, object]] = {
            sector: {
                "companies": [],
                "news_sentiment": [],
                "allowed_citation_ids": set(),
            }
            for sector in SECTORS
        }

        ticker_to_sector: dict[str, SectorName] = {}
        warnings: list[str] = []

        for company in agent_input.companies:
            if company.sector not in SECTORS:
                raise SectorAgentError(
                    f"Unknown sector for {company.ticker}: {company.sector}"
                )

            sector = company.sector
            if company.ticker in ticker_to_sector:
                raise SectorAgentError(
                    f"Duplicate company ticker: {company.ticker}"
                )

            ticker_to_sector[company.ticker] = sector

            if not company.source_citation_ids:
                raise SectorAgentError(
                    f"Company {company.ticker} has no source citations"
                )

            company_evidence: dict[str, object] = {
                "ticker": company.ticker,
                "company_name": company.company_name,
                "source_citation_ids": company.source_citation_ids,
            }

            if company.price_as_of_date is not None:
                company_evidence["price_as_of_date"] = (
                    company.price_as_of_date.isoformat()
                )
                if company.closing_price is not None:
                    company_evidence["closing_price"] = str(
                        company.closing_price
                    )
            elif company.closing_price is not None:
                warnings.append(
                    f"{company.ticker}: closing price omitted because "
                    "its observation date was not supplied."
                )

            if company.price_change_pct is not None:
                company_evidence["price_change_pct"] = str(
                    company.price_change_pct
                )
                company_evidence["price_change_period"] = (
                    company.price_change_period
                )

            if (
                company.pe_ratio is not None
                or company.earnings_growth_pct is not None
            ):
                warnings.append(
                    f"{company.ticker}: P/E and earnings growth omitted "
                    "because verified point-in-time availability dates "
                    "are not represented in the current contract."
                )

            sector_data[sector]["companies"].append(company_evidence)
            sector_data[sector]["allowed_citation_ids"].update(
                company.source_citation_ids
            )

        unlinked_news_count = 0
        conflicting_news_count = 0

        for item in agent_input.news_sentiment:
            explicit_sectors = set(item.related_sectors).intersection(
                SECTORS
            )

            ticker_sectors = {
                ticker_to_sector[ticker]
                for ticker in item.related_tickers
                if ticker in ticker_to_sector
            }

            if explicit_sectors and ticker_sectors:
                if explicit_sectors != ticker_sectors:
                    conflicting_news_count += 1
                    continue

            linked_sectors = explicit_sectors or ticker_sectors

            if not linked_sectors:
                unlinked_news_count += 1
                continue

            news_evidence = {
                "news_id": item.news_id,
                "headline": item.headline,
                "published_at": item.published_at.isoformat(),
                "sentiment_label": item.sentiment_label,
                "sentiment_score": str(item.sentiment_score),
                "source_citation_id": item.source_citation_id,
            }

            for sector in linked_sectors:
                sector_data[sector]["news_sentiment"].append(
                    news_evidence
                )
                sector_data[sector]["allowed_citation_ids"].add(
                    item.source_citation_id
                )

        if unlinked_news_count:
            warnings.append(
                f"{unlinked_news_count} news item(s) were excluded "
                "because no explicit sector or matching company ticker "
                "linked them to the supplied universe."
            )

        if conflicting_news_count:
            warnings.append(
                f"{conflicting_news_count} news item(s) were excluded "
                "because their ticker and sector tags conflicted."
            )

        allowed_by_sector: dict[SectorName, set[str]] = {}

        for sector in SECTORS:
            allowed_ids = set(
                sector_data[sector]["allowed_citation_ids"]
            )

            if not allowed_ids:
                raise SectorAgentError(
                    f"No cited evidence was supplied for {sector}. "
                    "The Sector Agent requires evidence for all six sectors."
                )

            allowed_by_sector[sector] = allowed_ids
            sector_data[sector]["allowed_citation_ids"] = sorted(
                allowed_ids
            )

        used_ids = set().union(*allowed_by_sector.values())
        citations_by_id = {
            citation.source_id: citation
            for citation in agent_input.source_citations
        }

        evidence = {
            "as_of_date": agent_input.as_of_date.isoformat(),
            "universe_version": "psx_v1",
            "sectors": [
                {
                    "sector": sector,
                    **sector_data[sector],
                }
                for sector in SECTORS
            ],
            "available_sources": [
                {
                    "source_id": source_id,
                    "source_name": citations_by_id[source_id].source_name,
                    "url": citations_by_id[source_id].url,
                    "published_at": (
                        citations_by_id[source_id].published_at.isoformat()
                        if citations_by_id[source_id].published_at
                        else None
                    ),
                }
                for source_id in sorted(used_ids)
            ],
        }

        if any(
            sector_data[sector]["news_sentiment"]
            for sector in SECTORS
        ):
            warnings.append(
                "FinBERT sentiment is an unvalidated proxy for Pakistani "
                "financial news and is treated as supporting context only."
            )

        warnings.append(
            "Analysis is limited to the records supplied in this run; "
            "it does not represent a verified live PSX market feed."
        )

        return evidence, allowed_by_sector, warnings
