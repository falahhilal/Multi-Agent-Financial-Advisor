# SDS diagram index

All diagrams were reverse-engineered from the code in this repository
(backend, frontend, jobs, workflows). The documentation was used only where
the code agrees with it. Disagreements are listed in
`analysis/architecture-analysis.md` §I and summarised at the end of this file.
Where one diagram would be too crowded, a diagram type has several diagrams
(for example 04–04d, 05–05c, 08a–08f).

**Basis.** The backend is drawn from `main` (commit `084f077`, same code as
local `8ff879c`). The frontend's connection to the API is drawn from Falah's
branch `feature/frontend-integration` (commit `646287c`), which is **not yet
merged into `main`**; every diagram that depends on it says so in its status
line. If that branch changes before it is merged, re-check 01, 02, 03, 06,
08a, 10a, 11 and the §8.2 screenshots.

- **Sources**: `docs/sds/diagrams/` (HTML with inline SVG; each page also
  has its caption, status and evidence list).
- **Exports**: `docs/sds/exports/svg/`, `exports/png/` (2× scale) and
  `exports/pdf/` (vector, diagram only). Each export has the same base name
  as its source.
- **Kept small on purpose**: a diagram is included only if it shows
  something no other diagram shows. The hourly RSS job sequence and the
  debate-round activity were removed on 2026-12-06 (covered by 07a/13a and
  by 08e/09b), as were the claim-checker and retrieval class diagrams
  (covered by 13c and 13b), as were the wizard's capital step and the analysis page's
  empty state.
- **For the SDS Word document**: `docs/sds/exports/for-sds-doc/`, one SVG
  and one JPG per diagram, plus one JPG per UI screenshot.
  - **SVG**: text converted to outlines, so it looks the same in Word
    without the web fonts. The text in it cannot be edited or searched.
  - **JPG**: 2× scale, about 2560–2880 px wide.
- **UI design (§8.2)**: real screenshots, not drawings. The PNG originals
  are in `docs/sds/diagrams/12-ui-design/` and `exports/png/`.
  - **How they were taken**: the frontend of branch `feature/frontend-integration`
    (commit `646287c`) ran with `next dev`, in live-API mode
    (`NEXT_PUBLIC_DEMO_MODE=false`). Chromium captured a 1440 px wide window
    at 2× scale.
  - **The run shown**: the analysis screenshots (12e-1 to 12e-3) show saved
    run `5082c57f` from HF `pipeline_runs/` (2024-06-03, all five agents,
    git `610aed0`). It was put into the page's `sessionStorage` under the
    key the create page uses after a submit; no request was sent to the API
    or to Groq.
  - **Times**: the start times shown are in local time (PKT).
- **Generator**: `docs/sds/build/` (`py -3.12 build.py [filter]`).
  Validation: `sh check.sh <filter>`.
- **Status values**:
  - **Implemented**: everything drawn exists and runs in the code.
  - **Partial**: drawn as it exists, but part of it is a prototype or not
    wired up.
  - **Proposed**: planned, not in the code. No diagram has this status:
    planned work is described in captions, never drawn as if it existed.

| # | Name | SDS section | Path (under `docs/sds/diagrams/`) | Purpose | Evidence (main files) | Status | Limitations |
|---|---|---|---|---|---|---|---|
| 01 | System-level architecture | §3.1 | `01-system-level-architecture.html` | Main runtime components, external services and data stores | `backend/app/main.py`, `api/routes.py`, `orchestration/composition.py`, `orchestration/pipeline.py`, `frontend/src/app` | Implemented | The frontend-to-API call is on an unmerged branch. On `main` the frontend is not connected |
| 02 | Software architecture (layers) | §3.2 | `02-software-architecture.html` | Six logical layers and the shared contracts | `frontend/src/app`, `backend/app/{api,orchestration,agents,quant,grounding,rag,data,schemas}` | Implemented | On branch feature/frontend-integration (ffcf76f) L1 calls L2 only from the create page; the analysis, portfolio, audit and runs pages show the returned run from sessionStorage |
| 03 | Deployment | §3.3 | `03-deployment-diagram.html` | The deployment the configuration confirms: local Uvicorn/Next.js dev servers, GitHub Actions jobs, Groq, HF Hub | `backend/API_IMPLEMENTATION_NOTES.md`, `frontend/package.json`, `.github/workflows/*.yml`, `.env.example` files | Implemented (dev only) | No production hosting is defined, so none is drawn. The Uvicorn port is the default (8000), not set explicitly. The browser-to-API call (CORS) is on an unmerged branch |
| 04 | Logical data model: overview | §5.1 | `04-entity-relationship-diagram.html` | How the file-based datasets relate | `backend/universe/psx_v1.yaml`, `jobs/company_schemas.py`, `jobs/news_common.py`, `jobs/news_tags.py` | Implemented | There is no RDBMS. Keys are enforced by job code and Pydantic, not by a DBMS |
| 04a | Data model: company and reference data | §5.1a | `04a-erd-company-data.html` | Universe, prices, corporate actions, fundamentals | `universe/psx_v1.yaml`, `jobs/company_schemas.py`, `jobs/company_ingest.py`, `app/quant/universe.py` | Implemented | The physical Parquet types of the Decimal fields are not pinned in code |
| 04b | Data model: macro and SBP | §5.1b | `04b-erd-macro-sbp-data.html` | Macro series, SBP documents, chunks and vector records | `jobs/easydata.py`, `jobs/macro_*.py`, `jobs/macro_sbp_documents.py`, `app/rag/ingest/sbp_chunks.py` | Implemented | Shows logical fields only, not every column |
| 04c | Data model: news | §5.1c | `04c-erd-news-data.html` | Articles, FinBERT scores, ticker tags, run logs | `jobs/news_common.py`, `jobs/news_rss.py`, `jobs/news_gdelt*.py`, `jobs/news_finbert.py`, `jobs/news_tags.py` | Implemented | The backfill datasets are summarised as one entity |
| 04d | Data model: run record | §5.1d | `04d-erd-run-record.html` | Structure of the `RunResult` JSON | `app/schemas/{run,portfolio,debate,risk_profiler}.py` | Implemented | Not persisted by the API. No audit table or hash chain exists (Rule 7 is planned) |
| 05 | Class diagram: orchestration | §5.2 | `05-class-diagram-orchestration.html` | Pipeline, step dataclasses, MarketAgentView | `orchestration/{state,pipeline,composition,investor}.py` | Implemented | Functions are shown as «module» classes |
| 05b | Class diagram: agents | §5.2b | `05b-class-diagram-agents.html` | Agent classes and their LLM client | `agents/{macro,sector,debate,portfolio_constructor,risk_profiler}.py` (`StructuredChatModel` is a Protocol declared in macro, sector and debate) | Implemented | Private helpers are omitted. The rebalance branch is reachable only from `scripts/run_rebalance_check.py` |
| 05c | Class diagram: API | §5.2c | `05c-class-diagram-api.html` | FastAPI app, routes and request/response models | `app/main.py`, `api/routes.py`, `api/schemas.py`, `schemas/run.py` | Implemented | No authentication, persistence or SSE endpoint |
| 06 | DFD level 0 (context) | §4.1 | `06-dfd-level-0.html` | The system and its five external entities | `api/routes.py`, `orchestration/composition.py`, `backend/jobs/`, `.github/workflows/` | Implemented | The investor reaches the API through the web questionnaire (unmerged branch) or directly |
| 07a | DFD level 1: data preparation | §4.2a | `07a-dfd-level-1-data-preparation.html` | Offline processes 1–3 (collect, enrich news, build index) | `jobs/*.py`, `jobs/rag_build.py`, `rag/ingest/sbp_chunks.py` | Implemented | Process 1 groups about 20 loaders. Manual HF-to-local copies are not a process in the code, so they are not drawn |
| 07b | DFD level 1: recommendation run | §4.2b | `07b-dfd-level-1-recommendation-run.html` | Online processes 4–8 | `orchestration/*.py`, `agents/*.py`, `data/news.py`, `data/macro_indicators.py`, `rag/retrievers.py` | Implemented | Groq flows are omitted for clarity. The capital flow to process 8 is stated in the caption, not drawn. Rebalance is rejected (501) |
| 08a | Sequence: create run via API | §6.1a | `08-sequence-diagrams/08a-api-create-run.html` | `POST /api/v1/runs` end to end | `api/routes.py:30-82`, `orchestration/composition.py`, `orchestration/pipeline.py` | Implemented | The web client is on an unmerged branch |
| 08b | Sequence: pipeline step order | §6.1b | `08-sequence-diagrams/08b-pipeline-step-order.html` | Step order, the parallel market steps and failure handling | `orchestration/pipeline.py:72-180` | Implemented | Step events are not streamed |
| 08c | Sequence: macro analysis | §6.1c | `08-sequence-diagrams/08c-macro-analysis.html` | Indicators + retrieval → LLM → validation → claim enforcement | `orchestration/composition.py:74-118`, `agents/macro.py:277-369`, `rag/retrievers.py` | Implemented | The synthetic indicator passages are described in the caption, not drawn |
| 08d | Sequence: sector analysis | §6.1d | `08-sequence-diagrams/08d-sector-analysis.html` | Companies + news evidence → LLM → citation-scope check | `orchestration/composition.py:143-190`, `data/news.py`, `agents/sector.py:119-230` | Implemented | No claim enforcement on this output. The prompt is inline, not a versioned file |
| 08e | Sequence: structured debate | §6.1e | `08-sequence-diagrams/08e-debate.html` | Disputed topics, 3 rounds, one re-prompt, resolution | `agents/debate.py:169-330`, `prompts/debate_side_v1.md` | Implemented | Follows ADR-0006, which is still Proposed |
| 08f | Sequence: portfolio construction | §6.1f | `08-sequence-diagrams/08f-portfolio-construction.html` | Quant allocation → output → LLM prose with fallback | `agents/portfolio_constructor.py:201-460`, `quant/allocation.py`, `quant/portfolio_output.py` | Implemented | Shows the new-portfolio path only. The rebalance branch is stated in the status line and is unreachable from the API |
| 09a | State: pipeline step and run | §6.2a | `09-state-transition-diagrams/09a-pipeline-step-state.html` | Step states (ok / failed / skipped) and run status | `orchestration/pipeline.py:80-180`, `schemas/run.py:30-63` | Implemented | Pending and Running exist only in memory |
| 09b | State: one debate topic | §6.2b | `09-state-transition-diagrams/09b-debate-topic-state.html` | Consensus vs disputed topic through 3 rounds to decided / unresolved | `agents/debate.py:64-520`, `quant/allocation.py:102-128` | Implemented | — |
| 10a | Activity: end-to-end run | §6.3a | `10-activity-diagrams/10a-end-to-end-run.html` | Swimlane from request to response | `api/routes.py`, `orchestration/pipeline.py`, `agents/`, `quant/allocation.py` | Implemented | The web client is on an unmerged branch |
| 10b | Activity: risk profiling | §6.3b | `10-activity-diagrams/10b-risk-profiling.html` | Points → level → limits → flags | `agents/risk_profiler.py:40-240` | Implemented | The seven flag rules are summarised in one action, not drawn one by one |
| 10c | Activity: allocation algorithm | §6.3c | `10-activity-diagrams/10c-allocation-algorithm.html` | Tie-break, budget, tilts, caps, CASH | `quant/allocation.py:82-400`, `quant/params/allocation_v1.yaml` | Implemented | The within-sector split is equal: inverse-volatility selection exists but gets no prices |
| 11 | Screen navigation | §8.1 | `11-screen-navigation.html` | Routes and sidebar navigation | `frontend/src/app/**/page.tsx`, `components/app-shell.tsx` | Partial | Create and Analysis call the API (unmerged branch); the other pages show demo data. In-page links are listed in a note |
| 12a | UI: landing page | §8.2 | `12-ui-design/12a-landing.png` | `/`, first screen (hero and key figures) | `frontend/src/app/page.tsx` | Implemented | Marketing page. The brand name is still the placeholder "NAME" |
| 12b | UI: overview | §8.2 | `12-ui-design/12b-overview.png` | `/app` dashboard | `frontend/src/app/app/page.tsx`, `lib/demo-data.ts` | Partial | Shows demo data only, and still labels Macro, Debate and Constructor "Planned" |
| 12c-1 | UI: create portfolio, step 1 | §8.2 | `12-ui-design/12c-create-step1-portfolio-type.png` | New portfolio or rebalance | `frontend/src/app/app/create/page.tsx` | Implemented | Rebalance is shown but disabled ("Unavailable") |
| 12c-2 | UI: create portfolio, step 2 | §8.2 | `12-ui-design/12c-create-step2-investor-profile.png` | Investor-profile questions (Risk Profiler input) | `frontend/src/app/app/create/page.tsx` | Implemented | Default answers shown |
| 12c-3 | UI: create portfolio, step 4 | §8.2 | `12-ui-design/12c-create-step4-review.png` | Review and "Generate recommendation" (posts to `POST /api/v1/runs`) | `frontend/src/app/app/create/page.tsx`, `lib/api.ts` | Implemented | Captured in live-API mode; the button was not pressed. Step 3 (one capital field) is not shown |
| 12d | UI: my portfolio | §8.2 | `12-ui-design/12d-portfolio.png` | `/app/portfolio` | `frontend/src/app/app/portfolio/page.tsx` | Partial | Shows demo data only |
| 12e-1 | UI: analysis of a run, top | §8.2 | `12-ui-design/12e-analysis-run-top.png` | Run header, pipeline status, Risk Profiler and Macro Agent cards | `frontend/src/app/app/analysis/page.tsx` | Implemented | Shows saved run 5082c57f (see note above). Before any run, the page shows a "No pipeline result found" message instead |
| 12e-2 | UI: analysis of a run, debate | §8.2 | `12-ui-design/12e-analysis-run-debate.png` | Debate Agent card: three rounds of arguments | `frontend/src/app/app/analysis/page.tsx` | Implemented | Card only (cropped from the page) |
| 12e-3 | UI: analysis of a run, portfolio | §8.2 | `12-ui-design/12e-analysis-run-portfolio.png` | Portfolio Constructor card: allocation table and audit entries | `frontend/src/app/app/analysis/page.tsx` | Implemented | Card only (cropped from the page) |
| 12f | UI: audit trail | §8.2 | `12-ui-design/12f-audit-trail.png` | `/app/audit` | `frontend/src/app/app/audit/page.tsx` | Partial | Illustrative only; no persisted audit trail exists |
| 12g | UI: run inspector | §8.2 | `12-ui-design/12g-run-inspector.png` | `/app/runs` | `frontend/src/app/app/runs/page.tsx` | Partial | Placeholder page. The endpoint it cites does not exist |
| 13a | News data pipeline | §9.1 | `13-domain-specific/13a-news-data-pipeline.html` | Publishers → articles → FinBERT → tags → Sector Agent | `jobs/news_*.py`, `jobs/config/news_tags.yaml`, `app/data/news.py`, `.github/workflows/*.yml` | Implemented | The archive loaders are grouped as one node |
| 13b | RAG index and point-in-time retrieval | §9.2 | `13-domain-specific/13b-rag-point-in-time-retrieval.html` | SBP PDFs → chunks → Chroma → retriever (cut-off, top 3) → Macro Agent | `jobs/macro_sbp_documents.py`, `jobs/rag_build.py`, `rag/*.py`, `orchestration/composition.py` | Implemented | Who runs `rag_build`, and how often, is not documented |
| 13c | Claim enforcement | §9.3 | `13-domain-specific/13c-claim-enforcement.html` | Extract → verify → record → block or log_only | `grounding/*.py`, `agents/macro.py` | Partial | Applied to Macro Agent output only. Rule 2 asks for every agent |
| 13d | Profile-isolation boundary | §9.4 | `13-domain-specific/13d-profile-isolation-boundary.html` | What each agent can see | `orchestration/{state,pipeline,composition}.py`, `schemas/{risk_profiler,portfolio}.py`, `tests/isolation/` | Implemented | The capital reaches the Constructor, contrary to Rule 1 (discrepancy 16) |

## Not drawn

- **ML model training.** No model is trained here. The LLM is hosted by
  Groq; FinBERT and the sentence-transformer model are used pretrained, for
  inference only.
- **Proposed PostgreSQL schema and audit table.** They are not defined
  anywhere in the code. Only the actual file-based data model is drawn.
- **Authentication or user-account flow.** Neither exists.

## Discrepancies (summary)

Full table with evidence: `analysis/architecture-analysis.md` §I.

1. The "repository status" section of CLAUDE.md and AGENTS.md says no
   agents, quant, schemas or frontend exist; all of them exist.
2. No PostgreSQL, SQLAlchemy or Alembic, and no audit table with a hash
   chain.
3. No LangGraph, LangSmith or LlamaIndex. The code uses plain Python and
   its own Chroma wrapper.
4. No SSE live trace.
5. The Debate Agent holds no constraints; ties are broken in quant
   (ADR-0006 is still Proposed).
6. Claim enforcement runs on Macro output only.
7. The frontend labels implemented agents as "Planned". On the
   unmerged frontend-integration branch the analysis page shows each
   step's real status, but the overview page still says "Planned".
8. The run inspector cites a `GET /api/runs/{run_id}` endpoint that does
   not exist.
9. The 501 message says the rebalance solver is missing, but the
   Constructor has it; only the API wiring is missing.
10. A comment says `/health` is degraded until a factory is registered,
    but a factory is always registered.
11. The frontend types are hand-written, not generated from OpenAPI
    (fixed on the unmerged frontend-integration branch).
12. A run takes about 4–5 minutes, not the 45 s target.
13. Risk metrics are `None`, because prices are unadjusted.
14. Corporate-action and fundamentals paths differ from `data/README.md`.
15. ADR-0005 is Withdrawn, but CLAUDE.md says Proposed.
16. The investable capital reaches the Portfolio Constructor (Rule 1
    says it never does).
