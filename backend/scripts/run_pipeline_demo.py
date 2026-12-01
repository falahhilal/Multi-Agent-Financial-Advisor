"""End-to-end pipeline run on real news with the real Groq model.

Real: Risk Profiler (synthetic investor answers, Rule 9), Sector Agent and
Debate Agent (Groq), point-in-time news evidence (news_ticker_tags on HF).

Placeholders, clearly labelled in the output, until they are on main:
- Macro Agent (Mahrukh): a neutral view on every sector, citing a synthetic
  placeholder source.
- Portfolio Constructor (Mahrukh): 100% CASH, which satisfies any risk
  constraints; no allocation logic is invented here.
- Company data in the Sector input carries no prices (Falah's company
  pipeline is not wired in yet): companies cite the universe file only.

Needs GROQ_API_KEY, GROQ_MODEL and HF_TOKEN (from .env or the environment).
Run from backend/::

    python -m scripts.run_pipeline_demo --as-of 2024-06-03 --out run.json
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
from app.agents import risk_profiler  # noqa: E402
from app.agents.sector import SectorAnalysisAgent  # noqa: E402
from app.data import news  # noqa: E402
from app.orchestration import investor  # noqa: E402
from app.orchestration.pipeline import run_pipeline  # noqa: E402
from app.orchestration.state import (  # noqa: E402
    ConstructorStep,
    MarketAgentView,
    MarketSteps,
    Pipeline,
)
from app.schemas.common import SourceCitation  # noqa: E402
from app.schemas.macro import MacroAgentInput, MacroAgentOutput  # noqa: E402
from app.schemas.portfolio import (  # noqa: E402
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PortfolioConstructorOutput,
)
from app.schemas.risk_profiler import (  # noqa: E402
    InvestorQuestionnaire,
    RiskProfilerInput,
)
from app.schemas.sector import CompanySnapshot, SectorAgentInput  # noqa: E402

UNIVERSE = BACKEND / "universe" / "psx_v1.yaml"
PLACEHOLDER = "PLACEHOLDER (not yet integrated)"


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


def placeholder_macro(as_of: date, now: datetime) -> MacroAgentOutput:
    cite = "placeholder-macro"
    view = {
        "sector_views": [
            {
                "sector": s,
                "stance": "neutral",
                "confidence_score": Decimal("0.5"),
                "source_citation_ids": [cite],
            }
            for s in news.SECTORS
        ],
        "overall_stock_view": {
            "view": "hold",
            "confidence_score": Decimal("0.5"),
            "source_citation_ids": [cite],
        },
    }
    return MacroAgentOutput(
        status="partial",
        as_of=datetime(as_of.year, as_of.month, as_of.day, tzinfo=timezone.utc),
        macro_stance="neutral",
        key_findings=[
            {
                "finding": f"{PLACEHOLDER}: Macro Agent output",
                "impact": "neutral",
                "explanation": "Neutral stand-in until the Macro Agent is merged.",
                "source_citation_ids": [cite],
            }
        ],
        market_view=view,
        confidence_score=Decimal("0.5"),
        source_citations=[
            SourceCitation(
                source_id=cite,
                source_name=f"{PLACEHOLDER}: synthetic macro view",
                retrieved_at=now,
            )
        ],
        warnings=[f"{PLACEHOLDER}: Macro Agent output is synthetic."],
    )


def placeholder_constructor(
    inp: PortfolioConstructorInput, ctx: PortfolioBuildContext
) -> PortfolioConstructorOutput:
    total = ctx.investable_capital_pkr
    return PortfolioConstructorOutput(
        status="partial",
        as_of_date=inp.as_of_date,
        portfolio_mode=ctx.portfolio_mode,
        total_portfolio_value_pkr=total,
        allocations=[
            {
                "ticker": "CASH",
                "weight_pct": Decimal("100"),
                "amount_pkr": total,
                "rationale": f"{PLACEHOLDER}: Portfolio Constructor stand-in.",
            }
        ],
        constraints_applied=inp.risk_constraints,
        debate_summary=inp.debate_output.debate_summary,
        winning_agent=inp.debate_output.winning_agent,
        tie_breaker_triggered=False,
        confidence_score=inp.debate_output.confidence_score,
        audit_trail=[
            {
                "sequence": 1,
                "timestamp": datetime.now(timezone.utc),
                "actor": "portfolio_constructor",
                "step": "placeholder",
                "explanation": f"{PLACEHOLDER}: all cash until quant is merged.",
            }
        ],
        warnings=[f"{PLACEHOLDER}: allocation is all cash, not a recommendation."],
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
        return MacroAgentInput.model_construct(as_of=now)  # unused by placeholder

    def build_context(q: InvestorQuestionnaire) -> PortfolioBuildContext:
        return PortfolioBuildContext(
            as_of_date=as_of,
            portfolio_mode=q.portfolio_mode,
            investable_capital_pkr=q.investable_capital_pkr,
        )

    model = os.environ.get("GROQ_MODEL", "")
    pipeline = Pipeline(
        investor=investor.seal(synthetic_investor(), build_context),
        market=MarketSteps(
            macro_input=macro_input,
            sector_input=sector_input,
            macro=lambda _: placeholder_macro(as_of, now),
            sector=SectorAnalysisAgent.from_groq_env().run,
            debate=debate_agent.DebateAgent.from_groq_env().run,
        ),
        constructor=ConstructorStep(run=placeholder_constructor),
        component_versions={
            "risk_rules": risk_profiler.RULES_VERSION,
            "debate_prompt": debate_agent.PROMPT_VERSION,
            "model": f"groq:{model}",
            "news_tags": f"{news.TAGS_PATH}@{args.tags_revision or 'main'}",
            "macro": PLACEHOLDER,
            "portfolio_constructor": PLACEHOLDER,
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
