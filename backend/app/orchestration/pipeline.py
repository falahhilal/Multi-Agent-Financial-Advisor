"""The recommendation pipeline: one run from answers to allocation.

Order (CLAUDE.md, ADR-0006):

1. Risk Profiler (investor side) - first, so the constraints exist before any
   market opinion is formed.
2. Macro and Sector, in parallel, each from a ``MarketAgentView`` (the date
   only).
3. Debate, from the Macro and Sector outputs only.
4. Portfolio Constructor, from the constraints, the debate and quant's build
   context; it applies quant's tie-breaker to unresolved sectors.

A failed step stops the run: the result records which step failed and keeps
the outputs produced so far. Steps are never retried here (Rule 2). Every
run records its git SHA, universe version and component versions (Rule 4).
"""

from __future__ import annotations

import subprocess
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeVar

from app.orchestration.state import MarketAgentView, Pipeline
from app.schemas.debate import DebateInput, DebateOutput
from app.schemas.macro import MacroAgentOutput
from app.schemas.portfolio import PortfolioConstructorInput, PortfolioConstructorOutput
from app.schemas.risk_profiler import RiskProfilerOutput
from app.schemas.run import RunMetadata, RunResult, StepName, StepRecord
from app.schemas.sector import SectorAgentOutput

T = TypeVar("T")
StepEvent = Callable[[StepRecord], None]
ORDER: tuple[StepName, ...] = (
    "risk_profiler",
    "macro",
    "sector",
    "debate",
    "portfolio_constructor",
)


class StepFailed(RuntimeError):
    def __init__(self, step: StepName, error: BaseException) -> None:
        super().__init__(f"{step}: {type(error).__name__}: {error}")
        self.step = step


def _now() -> datetime:
    return datetime.now(timezone.utc)


def git_sha() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def run_pipeline(
    pipeline: Pipeline,
    as_of_date: date,
    *,
    on_event: StepEvent | None = None,
    run_id: str | None = None,
) -> RunResult:
    """Run every step once and return the full record of the run."""
    started = _now()
    records: dict[StepName, StepRecord] = {}

    def emit(rec: StepRecord) -> None:
        records[rec.step] = rec
        if on_event is not None:
            on_event(rec)

    def step(name: StepName, fn: Callable[[], T]) -> T:
        t0 = _now()
        try:
            out = fn()
        except Exception as exc:  # recorded, then the run stops
            emit(
                StepRecord(
                    step=name,
                    status="failed",
                    started_at=t0,
                    finished_at=_now(),
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            )
            raise StepFailed(name, exc) from exc
        emit(
            StepRecord(step=name, status="succeeded", started_at=t0, finished_at=_now())
        )
        return out

    risk: RiskProfilerOutput | None = None
    macro: MacroAgentOutput | None = None
    sector: SectorAgentOutput | None = None
    debate: DebateOutput | None = None
    portfolio: PortfolioConstructorOutput | None = None
    failed: StepFailed | None = None
    try:
        risk = step("risk_profiler", pipeline.investor.profile)

        view = MarketAgentView(as_of_date=as_of_date)
        m = pipeline.market
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="market") as pool:
            macro_f = pool.submit(step, "macro", lambda: m.macro(m.macro_input(view)))
            sector_f = pool.submit(
                step, "sector", lambda: m.sector(m.sector_input(view))
            )
            try:
                macro = macro_f.result()
            except StepFailed as exc:
                failed = exc
            try:
                sector = sector_f.result()
            except StepFailed as exc:
                failed = failed or exc
        if failed:
            raise failed
        assert macro is not None and sector is not None
        debate_in = DebateInput(
            as_of_date=as_of_date, macro_output=macro, sector_output=sector
        )
        debate = step("debate", lambda: m.debate(debate_in))
        constructor_in = PortfolioConstructorInput(
            as_of_date=as_of_date,
            risk_constraints=risk.constraints,
            debate_output=debate,
        )
        portfolio = step(
            "portfolio_constructor",
            lambda: pipeline.constructor.run(
                constructor_in, pipeline.investor.build_context()
            ),
        )
    except StepFailed as exc:
        failed = exc

    for name in ORDER:  # steps never reached
        if name not in records:
            emit(StepRecord(step=name, status="skipped"))
    return RunResult(
        status="failed" if failed else "succeeded",
        as_of_date=as_of_date,
        metadata=RunMetadata(
            run_id=run_id or uuid.uuid4().hex,
            started_at=started,
            finished_at=_now(),
            git_sha=git_sha(),
            universe_version=(
                debate.market_view.universe_version if debate is not None else None
            ),
            component_versions=dict(pipeline.component_versions),
        ),
        steps=[records[name] for name in ORDER],
        failed_step=failed.step if failed else None,
        error=str(failed) if failed else None,
        risk_profile=risk,
        macro=macro,
        sector=sector,
        debate=debate,
        portfolio=portfolio,
    )
