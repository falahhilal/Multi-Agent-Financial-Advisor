"""Onboarding path: seal the investor's answers into the pipeline's investor
steps. Together with the Risk Profiler, the only code allowed to touch the
questionnaire (Rule 1; see tests/isolation).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from app.agents import risk_profiler
from app.orchestration.state import InvestorSteps
from app.schemas.portfolio import PortfolioBuildContext
from app.schemas.risk_profiler import InvestorQuestionnaire, RiskProfilerInput


def seal(
    risk_input: RiskProfilerInput,
    build_context: Callable[[InvestorQuestionnaire], PortfolioBuildContext],
) -> InvestorSteps:
    """Bind validated investor answers to the profiler and quant context."""
    questionnaire = risk_input.questionnaire

    return InvestorSteps(
        profile=lambda: risk_profiler.run(risk_input),
        build_context=lambda: build_context(questionnaire),
    )


def seal_request(
    questionnaire_data: Mapping[str, object],
    build_context: Callable[[InvestorQuestionnaire], PortfolioBuildContext],
) -> InvestorSteps:
    """Validate transport-independent onboarding data and seal investor steps.

    This is the conversion boundary between an external request and the
    internal Risk Profiler contract.
    """
    questionnaire = InvestorQuestionnaire.model_validate(questionnaire_data)
    risk_input = RiskProfilerInput(questionnaire=questionnaire)

    return seal(risk_input, build_context)
