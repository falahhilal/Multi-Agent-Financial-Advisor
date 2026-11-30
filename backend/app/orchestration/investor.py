"""Onboarding path: seal the investor's answers into the pipeline's investor
steps. Together with the Risk Profiler, the only code allowed to touch the
questionnaire (Rule 1; see tests/isolation).
"""

from __future__ import annotations

from collections.abc import Callable

from app.agents import risk_profiler
from app.orchestration.state import InvestorSteps
from app.schemas.portfolio import PortfolioBuildContext
from app.schemas.risk_profiler import InvestorQuestionnaire, RiskProfilerInput


def seal(
    risk_input: RiskProfilerInput,
    build_context: Callable[[InvestorQuestionnaire], PortfolioBuildContext],
) -> InvestorSteps:
    """Bind one investor's answers to the profiler and to quant's context.

    ``build_context`` turns the answers into ``PortfolioBuildContext``
    (capital, priced holdings); it belongs to quant and is never an LLM.
    """
    q = risk_input.questionnaire
    return InvestorSteps(
        profile=lambda: risk_profiler.run(risk_input),
        build_context=lambda: build_context(q),
    )
