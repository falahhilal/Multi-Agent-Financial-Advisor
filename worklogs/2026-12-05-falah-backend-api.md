# Session 2026-12-05 — backend API composition and integration

**Owner:** Falah Hilal

## Decisions and implementation boundaries

- Kept the HTTP `QuestionnaireRequest` transport contract separate from the internal `InvestorQuestionnaire` and Risk Profiler schemas. Conversion occurs at the onboarding/orchestration boundary through `investor.seal_request()`.
- Wired the default FastAPI application to a real composition factory rather than returning demo or fabricated results.
- Kept the first API composition scoped to new-portfolio requests. Rebalance remains an explicit HTTP 501 until its complete request-to-pricing-to-constructor path is implemented and tested.
- Kept unavailable company prices and fundamentals absent from Sector inputs instead of inventing values. The current Sector adapter supplies the PSX universe identity and point-in-time news evidence only.

## Work completed

### FastAPI and production composition

- Added the versioned API routes:
  - `GET /api/v1/health`
  - `POST /api/v1/runs`
- Added request and response schemas for questionnaire data, holdings, run creation, health and run results. Validation covers positive holding quantities/prices, capital requirements, required holdings for rebalance requests, and duplicate tickers.
- Added `backend/app/orchestration/composition.py` and registered `build_pipeline` in `backend/app/main.py` via `create_app(pipeline_factory=build_pipeline)`.
- The composition factory loads the repository-root `.env`, constructs the Macro, Sector, Debate and Portfolio Constructor Groq agents, initializes the SentenceTransformer embedding provider and the `macro_sbp` Chroma retriever, loads the PSX universe and news tags, and seals the validated investor request through `investor.seal_request()`.
- Registered component/version metadata for the risk rules, agent prompts, configured Groq model, news-tag revision, embedding provider and API composition configuration.
- Macro input construction selects the required macro series, validates source citations, and performs retrieval with the requested as-of date and retrieval timestamp.
- Sector input construction currently uses the configured PSX universe and point-in-time news evidence. Company price and fundamental snapshots are not yet connected to this adapter.
- The composition rejects non-`new` portfolio modes. The API route also returns the documented structured 501 for rebalance requests.

### Sector evidence and citation validation

- Clarified Sector prompt instructions so each sector view cites only its supplied `allowed_citation_ids`, while the overall market view cites source IDs supplied through `available_sources`.
- Clarified that a news article's `news_id` is not a citation ID; the exact `source_citation_id` must be used without constructing or modifying identifiers.
- Documented FinBERT sentiment as an unvalidated proxy; weak or mixed evidence should be treated neutrally with lower confidence.
- Preserved per-sector citation validation and validated overall citations against the allowed evidence set.
- Added a regression test rejecting an unknown overall-market citation.

### Documentation and tests

- Updated `backend/API_IMPLEMENTATION_NOTES.md` during the initial API work; this file now needs to reflect the production composition wiring and remaining data limitations before the PR is considered complete.
- Added composition tests with external/model dependencies mocked. The tests cover factory construction and the unsupported rebalance mode.
- Added Sector Agent citation regression coverage.

## Validation evidence

Commands and observed results from this session:

- `python -m pytest tests/api tests/orchestration tests/isolation -v -p no:cacheprovider --basetemp=.\\.pytest_tmp` — **19 passed, 1 warning**.
- `python -m pytest tests/orchestration/test_composition.py -v -p no:cacheprovider --basetemp=.\\.pytest_tmp` — **5 passed, 1 warning**.
- `python -m pytest tests/agents/test_sector_agent.py -v -p no:cacheprovider --basetemp=.\\.pytest_tmp` — **10 passed**.
- Full backend command: `python -m pytest -v -p no:cacheprovider --basetemp=.\\.pytest_tmp` — **1,217 passed, 1 failed, 1 skipped, 1 warning**. The sole failure was `tests/jobs/test_common.py::test_http_get_rate_limits_per_host`, a timing-sensitive interval assertion (observed about 0.172s against a 0.18s threshold).
- Isolated rerun of `tests/jobs/test_common.py::test_http_get_rate_limits_per_host` — **1 passed, 1 warning**. The full-suite run must still be reported with its one failure; the isolated rerun does not turn the full-suite result into a clean pass.
- `git diff --cached --check` passed for both implementation commits.
- `backend/pipeline-smoke-test.json` is generated smoke-test output and remains untracked/uncommitted.

## Git and branch history

- Created `8d23736 fix(sector): clarify evidence citation rules`.
- Created `c423037 feat(api): wire production pipeline composition`.
- Integrated the two remote branch commits `0070e60` (API transport documentation) and `7d4c23e` (Falah worklog) with merge commit `a71d27e`.
- The branch was pushed to `origin/feature/backend-api`; the remote branch is six commits ahead of `main` at the time of this update.
- No pull request has been opened yet.

## Remaining limitations and risks

1. Sector inputs do not yet include company price and fundamental snapshots. The API can compose and invoke the agents, but the Sector data path is not yet a complete market-data integration.
2. Rebalance remains unsupported by the HTTP pipeline and returns 501.
3. The full backend suite had one timing-sensitive failure, even though its isolated rerun passed.
4. The live pipeline requires `GROQ_API_KEY`, `GROQ_MODEL`, `HF_TOKEN`, the local macro Parquet data and a built `macro_sbp` Chroma namespace. Missing dependencies/data can prevent composition or execution.
5. The free Groq organization quota was exhausted during live runs. The configured model remains `openai/gpt-oss-120b`; no model change was made. Retrying after the quota reset is required for a fresh live run.

## Next steps

1. Keep `backend/API_IMPLEMENTATION_NOTES.md` synchronized with the actual registered composition factory, required configuration/data, new-portfolio scope and current Sector adapter limitation.
2. Wire point-in-time company prices and fundamentals into Sector inputs, with source citations and tests.
3. Add end-to-end API tests using the real composition boundary with controlled external dependencies, including successful new-portfolio execution and partial/failed agent steps.
4. Implement the complete rebalance path before changing the explicit 501 response.
5. Re-run the full backend suite; investigate the timing-sensitive rate-limit test if it recurs.
6. After the documentation and validation review, open a focused PR from `feature/backend-api` to `main`. Do not merge until the remaining data-path limitation and test status have been reviewed.
