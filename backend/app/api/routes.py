"""Versioned HTTP routes for recommendation runs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, HTTPException, Request, status

from app.orchestration.pipeline import run_pipeline
from .schemas import CreateRunRequest, HealthResponse, QuestionnaireRequest
from app.orchestration.state import Pipeline
from app.schemas.run import RunResult

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["advisor"])
PipelineFactory = Callable[[date, QuestionnaireRequest], Pipeline]


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    configured = request.app.state.pipeline_factory is not None
    return HealthResponse(
        status="ready" if configured else "degraded",
        pipeline_configured=configured,
    )


@router.post(
    "/runs",
    response_model=RunResult,
    status_code=status.HTTP_200_OK,
    summary="Create a portfolio recommendation run",
)
def create_run(payload: CreateRunRequest, request: Request) -> RunResult:
    """Execute the configured pipeline and return its complete run record.

    This is deliberately a synchronous route: FastAPI runs regular ``def``
    endpoints in its worker threadpool, keeping the event loop free while
    the agents perform blocking model and data operations.
    """
    if payload.questionnaire.portfolio_mode == "rebalance":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail={
                "code": "rebalance_not_wired",
                "message": (
                    "Rebalancing is part of the product contract, but the "
                    "Portfolio Constructor and orchestration pipeline do not "
                    "yet execute the rebalance solver."
                ),
            },
        )

    pipeline_factory: PipelineFactory | None = request.app.state.pipeline_factory
    if pipeline_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "pipeline_not_configured",
                "message": (
                    "The API is running, but no market-data and agent "
                    "composition factory has been registered."
                ),
            },
        )

    try:
        pipeline = pipeline_factory(payload.as_of_date, payload.questionnaire)
    except Exception as exc:  # configuration/data readiness, not an agent run
        logger.exception("Could not configure recommendation pipeline")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "pipeline_unavailable",
                "message": "The recommendation pipeline could not be configured.",
            },
        ) from exc

    # A failed agent step is still a completed, inspectable RunResult. The
    # pipeline records failed_step, skipped steps, partial outputs and error.
    return run_pipeline(pipeline, payload.as_of_date)
