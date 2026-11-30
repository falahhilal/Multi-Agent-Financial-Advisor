"""The record of one recommendation run: what the pipeline returns, the API
serves and the frontend shows. Owned by orchestration (Maryam); proposed for
team review as the shared "finished run" format.

It carries the investor's derived constraints (inside ``risk_profile``) but
never the questionnaire answers, capital or holdings (Rule 1).
"""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from .common import ContractModel, NonEmptyString
from .debate import DebateOutput
from .macro import MacroAgentOutput
from .portfolio import PortfolioConstructorOutput
from .risk_profiler import RiskProfilerOutput
from .sector import SectorAgentOutput

StepName = Literal[
    "risk_profiler",
    "macro",
    "sector",
    "debate",
    "portfolio_constructor",
]


class StepRecord(ContractModel):
    """One pipeline step, for the live trace and the run inspector."""

    step: StepName
    status: Literal["succeeded", "failed", "skipped"]
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None


class RunMetadata(ContractModel):
    """What is needed to reproduce the run (Rule 4)."""

    run_id: NonEmptyString
    started_at: datetime
    finished_at: datetime
    git_sha: str | None = None
    universe_version: str | None = None
    component_versions: dict[str, str] = Field(default_factory=dict)


class RunResult(ContractModel):
    schema_version: str = "1.0"
    status: Literal["succeeded", "failed"]
    as_of_date: date
    metadata: RunMetadata
    steps: list[StepRecord]
    risk_profile: RiskProfilerOutput | None = None
    macro: MacroAgentOutput | None = None
    sector: SectorAgentOutput | None = None
    debate: DebateOutput | None = None
    portfolio: PortfolioConstructorOutput | None = None
    failed_step: StepName | None = None
    error: str | None = None
