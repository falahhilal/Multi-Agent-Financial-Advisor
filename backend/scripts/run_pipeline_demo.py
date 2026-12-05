"""End-to-end pipeline run on real news with the real Groq model.

All five steps are real: Risk Profiler (synthetic investor answers, Rule 9),
Macro Agent, Sector Agent and Debate Agent (Groq), and Portfolio Constructor
(quant weights, Groq explanation text). Inputs: point-in-time news evidence
(news_ticker_tags on HF), macro indicators from data/macro/, and SBP passages
from the macro_sbp index.

- Company data in the Sector input carries no prices (Falah's company
  pipeline is not wired in yet): companies cite the universe file only.
- Portfolio metrics are not attached (prices are unadjusted).

Needs GROQ_API_KEY, GROQ_MODEL and HF_TOKEN (from .env at the repo root or the
environment), the macro parquet files under data/macro/ (from HF macro/), and
the macro_sbp index (``python -m jobs.rag_build --provider sentence``).
Run from backend/::

    python -m scripts.run_pipeline_demo --as-of 2024-06-03 --per-sector 3 --out run.json
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND.parent / ".env")

from app.agents import debate as debate_agent  # noqa: E402
from app.agents import macro as macro_agent  # noqa: E402
from app.agents import portfolio_constructor  # noqa: E402
from app.agents import risk_profiler  # noqa: E402
from app.agents.sector import SectorAnalysisAgent  # noqa: E402
from app.data.macro_indicators import load_macro_indicators  # noqa: E402
from app.data import news  # noqa: E402
from app.orchestration import investor  # noqa: E402
from app.orchestration.pipeline import run_pipeline  # noqa: E402
from app.orchestration.state import (  # noqa: E402
    ConstructorStep,
    MarketAgentView,
    MarketSteps,
    Pipeline,
)
from app.rag.embeddings.sentence import SentenceTransformerProvider  # noqa: E402
from app.rag.retrievers import Retriever  # noqa: E402
from app.rag.store import VectorStore  # noqa: E402
from app.agents.macro import build_macro_input  # noqa: E402
from app.schemas.common import SourceCitation  # noqa: E402
from app.schemas.macro import MacroAgentInput  # noqa: E402
from app.schemas.portfolio import PortfolioBuildContext  # noqa: E402
from app.schemas.risk_profiler import (  # noqa: E402
    InvestorQuestionnaire,
    RiskProfilerInput,
)
from app.schemas.sector import CompanySnapshot, SectorAgentInput  # noqa: E402

UNIVERSE = BACKEND / "universe" / "psx_v1.yaml"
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
    "Pakistan macroeconomic conditions: SBP monetary policy decisions and MPC minutes; "
    "inflation and CPI; T-bill yields; PKR exchange rates; foreign exchange reserves; "
    "money supply; Brent oil; and US interest rates and dollar conditions."
)
# Groq free tier allows 8000 tokens per minute for this model; k=8 requested 9411.
MACRO_RETRIEVAL_K = 3
DEMO_CONFIG = "pipeline_demo"


def synthetic_investor() -> RiskProfilerInput:
    """A made-up moderate investor (Rule 9: never real user data)."""
    return RiskProfilerInput(
        questionnaire=InvestorQuestionnaire(
            risk_tolerance="medium",
            time_horizon="long",
            investment_goal="balanced_growth",
            investment_experience="intermediate",
            maximum_acceptable_loss_pct=Decimal("15"),
            liquidity_need="medium",
            portfolio_mode="new",
            investable_capital_pkr=Decimal("1000000"),
            reaction_to_20pct_loss="hold",
        )
    )


def build_demo_macro_input(
    view: MarketAgentView, retriever: Retriever, now: datetime
) -> MacroAgentInput:
    as_of = datetime.combine(view.as_of_date, datetime.min.time(), tzinfo=timezone.utc)
    indicators, citations = load_macro_indicators(
        as_of, data_root=BACKEND.parent / "data" / "macro"
    )
    by_key = {indicator.series_key: indicator for indicator in indicators}
    missing_keys = [key for key in MACRO_SERIES_KEYS if key not in by_key]
    if missing_keys:
        raise ValueError(
            "Required macro indicator series missing as of "
            f"{view.as_of_date}: {', '.join(missing_keys)}"
        )
    selected = [by_key[key] for key in MACRO_SERIES_KEYS]

    citations_by_id = {citation.source_id: citation for citation in citations}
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
        retrieved_at=now,
    )
    return build_macro_input(
        as_of,
        selected,
        retrieval,
        indicator_citations=selected_citations,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--as-of", type=date.fromisoformat, default=date(2024, 6, 3))
    ap.add_argument("--tags-revision", help="pin the HF dataset revision")
    ap.add_argument("--out", type=Path, help="write the RunResult JSON here")
    ap.add_argument(
        "--per-sector",
        type=int,
        default=5,
        help="news articles per sector (Groq's free tier allows 8,000 tokens/minute)",
    )
    args = ap.parse_args(argv)
    as_of: date = args.as_of
    now = datetime.now(timezone.utc)

    missing_settings = [
        key for key in ("GROQ_API_KEY", "GROQ_MODEL") if not os.environ.get(key)
    ]
    if missing_settings:
        print(
            "Missing required Groq configuration: " + ", ".join(missing_settings),
            file=sys.stderr,
        )
        return 2

    macro = macro_agent.MacroAgent.from_groq_env()
    constructor = portfolio_constructor.PortfolioConstructor.from_groq_env()
    embedding_provider = SentenceTransformerProvider()
    retriever = Retriever(VectorStore(), "macro_sbp", embedding_provider)

    tags_file = news.download_news_tags(args.tags_revision)
    tickers = news.universe_ticker_sectors(UNIVERSE)
    evidence = news.news_evidence(
        news.read_news_tags(tags_file),
        as_of,
        retrieved_at=now,
        ticker_sectors=tickers,
        per_sector=args.per_sector,
    )
    print(f"News evidence for {as_of}: {evidence.counts}")

    import yaml

    uni = yaml.safe_load(UNIVERSE.read_text(encoding="utf-8"))
    uni_cite = SourceCitation(
        source_id="universe-psx_v1",
        source_name="PSX universe file psx_v1 (company list only, no prices)",
        retrieved_at=now,
    )

    def sector_input(view: MarketAgentView) -> SectorAgentInput:
        return SectorAgentInput(
            as_of_date=view.as_of_date,
            companies=[
                CompanySnapshot(
                    ticker=c["ticker"],
                    company_name=c["name"],
                    sector=c["sector"],
                    source_citation_ids=[uni_cite.source_id],
                )
                for c in uni["companies"]
            ],
            news_sentiment=evidence.items,
            source_citations=[uni_cite, *evidence.citations],
        )

    def macro_input(view: MarketAgentView) -> MacroAgentInput:
        return build_demo_macro_input(view, retriever, now)

    def build_context(q: InvestorQuestionnaire) -> PortfolioBuildContext:
        return PortfolioBuildContext(
            as_of_date=as_of,
            portfolio_mode=q.portfolio_mode,
            investable_capital_pkr=q.investable_capital_pkr,
        )

    model = os.environ["GROQ_MODEL"]
    pipeline = Pipeline(
        investor=investor.seal(synthetic_investor(), build_context),
        market=MarketSteps(
            macro_input=macro_input,
            sector_input=sector_input,
            macro=macro.run,
            sector=SectorAnalysisAgent.from_groq_env().run,
            debate=debate_agent.DebateAgent.from_groq_env().run,
        ),
        constructor=ConstructorStep(run=constructor.run),
        component_versions={
            "risk_rules": risk_profiler.RULES_VERSION,
            "debate_prompt": debate_agent.PROMPT_VERSION,
            "model": f"groq:{model}",
            "news_tags": f"{news.TAGS_PATH}@{args.tags_revision or 'main'}",
            "macro": macro_agent.PROMPT_VERSION,
            "portfolio_constructor": portfolio_constructor.PROMPT_VERSION,
            "embedding_provider": embedding_provider.name,
            "config": DEMO_CONFIG,
        },
    )

    def show(rec: object) -> None:
        print(f"  step: {rec.step:<22} {rec.status}")  # type: ignore[attr-defined]

    result = run_pipeline(pipeline, as_of, on_event=show)
    print(f"\nRun {result.metadata.run_id}: {result.status}")
    if result.error:
        print(f"  failed at {result.failed_step}: {result.error}")
    if result.risk_profile:
        c = result.risk_profile.constraints
        print(f"  risk: {c.risk_level}, shares <= {c.max_equity_pct}%")
    if result.sector:
        print("  sector view:")
        for v in result.sector.market_view.sector_views:
            print(f"    {v.sector:<28} {v.stance:<11} {v.confidence_score}")
    if result.debate:
        d = result.debate
        print(f"  debate: winner={d.winning_agent} unresolved={d.unresolved_sectors}")
        print(f"  {d.debate_summary}")
        for v in d.market_view.sector_views:
            print(f"    {v.sector:<28} {v.stance:<11} {v.confidence_score}")
        for w in d.warnings:
            print(f"  warning: {w}")
    if args.out:
        args.out.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        print(f"\nSaved {args.out}")
    return 0 if result.status == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
