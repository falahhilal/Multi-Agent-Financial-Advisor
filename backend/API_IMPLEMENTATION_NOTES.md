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

`POST /api/v1/runs` accepts `as_of_date` and the existing
`InvestorQuestionnaire` schema. A completed pipeline run returns the existing
`RunResult` schema, including partial outputs and failed/skipped step records.

## Important integration boundary

The repository currently has no application composition root or market-data
input builders that assemble `MacroAgentInput` and `SectorAgentInput` from the
stored datasets. The existing `run_pipeline()` requires a fully configured
`Pipeline` (investor steps, market steps and constructor). This patch therefore
uses an injected `PipelineFactory(date, InvestorQuestionnaire) -> Pipeline`.

The default app intentionally has no factory registered: health reports
`degraded`, and new-portfolio requests return a structured 503. This avoids
pretending the agents are wired or returning demo data from a live endpoint.
The next implementation task is the real composition factory and its macro /
sector data adapters.

Rebalance requests return a structured 501 for now. The schema accepts both
modes and the UI can preserve the selection, but the current Constructor,
pipeline and portfolio output builder still implement `new` mode only.

## Run locally

From `backend/`:

```powershell
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Set `FRONTEND_ORIGINS` to a comma-separated list if the frontend is not on
`http://localhost:3000`.
