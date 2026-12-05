# Backend API implementation notes

## Added files

- `app/main.py`: FastAPI application factory, CORS and Uvicorn entry point.
- `app/api/routes.py`: health and synchronous recommendation-run endpoints.
- `app/api/schemas.py`: HTTP request and health response models.
- `app/api/__init__.py`: API package.
- `tests/api/test_api.py`: endpoint contract tests.

## Endpoints

- `GET /api/v1/health`
- `POST /api/v1/runs`
- FastAPI-generated `/docs` and `/openapi.json`

`POST /api/v1/runs` accepts `as_of_date` and the API transport
`QuestionnaireRequest` schema. This is deliberately separate from the
internal `InvestorQuestionnaire` model to preserve the profile-isolation
boundary. A completed pipeline run returns the existing `RunResult` schema,
including partial outputs and failed/skipped step records.

## Important integration boundary

The repository currently has no registered application composition root or
market-data input builders that assemble `MacroAgentInput` and
`SectorAgentInput` from the stored datasets. The existing `run_pipeline()`
requires a fully configured `Pipeline` (investor steps, market steps and
constructor). This patch therefore uses an injected
`PipelineFactory(date, QuestionnaireRequest) -> Pipeline`.

The default app intentionally has no factory registered: health reports
`degraded`, and new-portfolio requests return a structured 503. This avoids
pretending the agents are wired or returning demo data from a live endpoint.
The next implementation task is the real composition factory and its macro /
sector data adapters. The `seal_request()` helper provides the transport-to-
internal investor-model conversion boundary, but is not yet called by a
production composition factory.

Rebalance requests return a structured 501 until the full pipeline and API
path is wired and verified. Component-level rebalance support in the
Portfolio Constructor does not by itself make the end-to-end API path ready.

## Run locally

From `backend/`:

```powershell
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Set `FRONTEND_ORIGINS` to a comma-separated list if the frontend is not on
`http://localhost:3000`.
