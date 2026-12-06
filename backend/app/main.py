"""FastAPI application entry point.

Run from the backend directory with:
    uvicorn app.main:app --reload

The transport layer is intentionally independent of the market-data
composition root. Register a PipelineFactory with ``create_app`` when the
macro/sector data adapters and agent dependencies are available.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import PipelineFactory, router
from app.orchestration.composition import build_pipeline


def _allowed_origins() -> list[str]:
    raw = os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    )
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def create_app(pipeline_factory: PipelineFactory | None = None) -> FastAPI:
    application = FastAPI(
        title="PSX Multi-Agent Financial Advisor API",
        version="1.0.0",
        description=(
            "API for investor profiling and portfolio recommendation runs. "
            "Recommendations are informational and do not place trades."
        ),
    )
    application.state.pipeline_factory = pipeline_factory
    application.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )
    application.include_router(router)
    return application


# The app can start before optional/private market-data dependencies exist.
# Until a composition factory is registered, /health reports degraded and
# POST /api/v1/runs returns a structured 503 rather than fabricating results.
app = create_app(pipeline_factory=build_pipeline)
