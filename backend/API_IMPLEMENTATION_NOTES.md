# Backend API implementation notes

## Endpoints

- `GET /api/v1/health`
- `POST /api/v1/runs`
- FastAPI-generated `/docs` and `/openapi.json`

`POST /api/v1/runs` accepts `as_of_date` and the API transport
`QuestionnaireRequest` schema. It does not expose the internal
`InvestorQuestionnaire` model directly. The onboarding boundary validates
and seals the request through `investor.seal_request()`.

A completed pipeline run returns the existing `RunResult` structure,
including partial outputs and failed/skipped step records.

## Application composition

The default application in `app/main.py` registers
`build_pipeline` through `create_app(pipeline_factory=build_pipeline)`.
The composition factory in `app/orchestration/composition.py` assembles:

- Risk Profiler onboarding steps from the validated transport questionnaire.
- Macro, Sector, Debate and Portfolio Constructor agents.
- Macro Parquet loading, source-citation validation and point-in-time RAG
  retrieval from the `macro_sbp` Chroma namespace.
- The configured PSX universe and point-in-time news evidence for Sector.
- Component/version metadata for prompts, rules, model, news tags, embeddings
  and composition configuration.

The composition loads the repository-root `.env` file. A live run requires
`GROQ_API_KEY`, `GROQ_MODEL`, `HF_TOKEN`, the local macro Parquet data and
a built `macro_sbp` Chroma namespace.

## Current integration limits

- The first composition supports **new portfolios only**. Rebalance requests
  return a structured HTTP 501, and the composition rejects non-new modes.
- The Sector adapter currently supplies company identity from
  `backend/universe/psx_v1.yaml` and point-in-time news evidence. Company
  price and fundamental snapshots are not yet wired into this adapter.
  Missing values are not fabricated.
- Macro input construction requires the configured macro series to exist as
  of the requested date and validates their source citations before invoking
  the Macro Agent.
- Missing environment configuration, local datasets or the vector-store
  namespace can prevent pipeline construction or execution.

## Local startup

From `backend/`:

```powershell
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Set `FRONTEND_ORIGINS` to a comma-separated list if the frontend is not on
`http://localhost:3000`.

## Validation

Targeted API, orchestration and isolation tests, composition tests and Sector
Agent tests have passed in the recorded runs. The most recent full backend
suite run recorded one timing-sensitive failure in
`tests/jobs/test_common.py::test_http_get_rate_limits_per_host`; its isolated
rerun passed. Do not report the full suite as completely green until a clean
full-suite rerun is recorded.
