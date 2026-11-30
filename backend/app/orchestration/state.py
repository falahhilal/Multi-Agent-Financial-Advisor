"""Narrowed views and the steps the pipeline calls (CLAUDE.md Rule 1).

Each agent is handed only what it may see:

* the market side (Macro and Sector input builders) gets ``MarketAgentView``,
  which has no profile field and no constraints field;
* the Debate gets the Macro and Sector outputs only (ADR-0006);
* the Portfolio Constructor gets the risk constraints, the debate output and
  the quant ``PortfolioBuildContext``.

The investor's answers never reach this module. Onboarding
(``app.orchestration.investor``) seals them inside two zero-argument steps,
``profile`` and ``build_context``; the pipeline only calls them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from app.schemas.common import ContractModel
from app.schemas.debate import DebateInput, DebateOutput
from app.schemas.macro import MacroAgentInput, MacroAgentOutput
from app.schemas.portfolio import (
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PortfolioConstructorOutput,
)
from app.schemas.risk_profiler import RiskProfilerOutput
from app.schemas.sector import SectorAgentInput, SectorAgentOutput


class MarketAgentView(ContractModel):
    """Everything the market side may know about a run: the date."""

    as_of_date: date


@dataclass(frozen=True)
class InvestorSteps:
    """The investor side of one run, sealed by onboarding."""

    profile: Callable[[], RiskProfilerOutput]
    build_context: Callable[[], PortfolioBuildContext]


@dataclass(frozen=True)
class MarketSteps:
    """Profile-blind steps. Input builders read point-in-time data only."""

    macro_input: Callable[[MarketAgentView], MacroAgentInput]
    sector_input: Callable[[MarketAgentView], SectorAgentInput]
    macro: Callable[[MacroAgentInput], MacroAgentOutput]
    sector: Callable[[SectorAgentInput], SectorAgentOutput]
    debate: Callable[[DebateInput], DebateOutput]


@dataclass(frozen=True)
class ConstructorStep:
    run: Callable[
        [PortfolioConstructorInput, PortfolioBuildContext], PortfolioConstructorOutput
    ]


@dataclass(frozen=True)
class Pipeline:
    investor: InvestorSteps
    market: MarketSteps
    constructor: ConstructorStep
    #: e.g. {"risk_profiler": "risk-rules-v1", "debate_prompt": "debate_side_v1",
    #: "model": "<GROQ_MODEL>"}; recorded on every run (Rule 4)
    component_versions: dict[str, str] = field(default_factory=dict)
