# Architecture analysis: PSX Multi-Agent Financial Advisor

Reverse-engineered from the repository at commit `8ff879c` (branch `main`,
2026-12-06). The frontend's connection to the API is taken from Falah's
branch `feature/frontend-integration` (commit `646287c`, not yet merged): it changes only `frontend/` (create and analysis
pages, `lib/api.ts`, generated `types/api.generated.ts`). This is the evidence base for every SDS diagram in
`docs/sds/diagrams/`. Paths are relative to the repository root. Where a
statement rests on a document rather than on code, the document is named.

Status words used throughout:

- **Implemented**: present in code and on the executed path.
- **Partial**: code exists but is not wired end to end, or only part of the
  documented behaviour exists.
- **Planned**: described in `docs/` or `CLAUDE.md`, no code.
- **External**: a third-party service or system the code calls.

---

## A. System overview

The system recommends a Pakistan Stock Exchange (PSX) portfolio for a retail
investor. It is a research prototype: the project's main deliverable is an
ablation study of hallucination and explanation quality (`CLAUDE.md`,
"Evaluation"). It never places trades (`CLAUDE.md` Rule 8;
`backend/app/main.py:31-34`).

One **recommendation run** works like this:

1. The investor's questionnaire is turned into hard risk limits by a
   rule-based **Risk Profiler**.
2. Two LLM agents analyse the market for a given date, in parallel and
   without seeing the investor: a **Macro Agent** (SBP indicators and
   retrieved SBP monetary-policy text) and a **Sector Agent** (PSX company
   list and point-in-time news).
3. A **Debate Agent** runs up to three rounds on the propositions where the
   two views differ.
4. A **Portfolio Constructor** turns the outcome into per-ticker weights.
   The weights come from deterministic quant code
   (`backend/app/quant/`); the LLM writes only the explanation.

The whole run is returned as one `RunResult` record
(`backend/app/schemas/run.py:51-63`).

Data for the agents is collected offline by ingestion jobs
(`backend/jobs/`). The jobs write Parquet files to a private Hugging Face
dataset, `fyp-psx-advisor/fyp-data`. They are run manually or by GitHub
Actions.

**What runs today.**

- The backend API (`POST /api/v1/runs`) and the command-line demo
  (`backend/scripts/run_pipeline_demo.py`) execute all five steps with real
  agents. Four saved runs are recorded in `docs/maryam-components.md` §7.
- The Next.js frontend: on branch `feature/frontend-integration` (commit `646287c`, not yet merged), the
  create page posts the questionnaire to `POST /api/v1/runs`, keeps the
  returned `RunResult` in `sessionStorage` and opens the analysis page,
  which renders it. The overview, portfolio, audit and run-inspector pages
  still show demo data. Rebalance is disabled in the UI. With demo mode on
  (the `frontend/.env.example` default) the create page cannot submit. On
  `main` the frontend is not connected.

---

## B. Technology stack

| Concern | In use (evidence) | Listed but unused (planned) |
|---|---|---|
| Backend language | Python 3.12 (`.github/workflows/news_rss_hourly.yml`; `backend/requirements.txt` header says 3.11 or 3.12) | — |
| Web API | FastAPI + Uvicorn (`backend/app/main.py`, `backend/app/api/routes.py`) | `sse-starlette` (no SSE route) |
| Contracts | Pydantic v2 models, `extra="forbid"` (`backend/app/schemas/common.py:24-31`) | `pydantic-settings` |
| LLM access | `langchain_openai.ChatOpenAI` pointed at Groq's OpenAI-compatible endpoint (`backend/app/agents/macro.py:302-329`, `sector.py:130-156`, `debate.py:178-204`, `portfolio_constructor.py:162-198`) | `anthropic`, `openai` clients, `langchain-anthropic` |
| LLM model | `GROQ_MODEL` env var; runs used `openai/gpt-oss-120b` (`docs/maryam-components.md`) | Claude / GPT-4o-mini (proposal) |
| Orchestration | Plain Python, `ThreadPoolExecutor` (`backend/app/orchestration/pipeline.py:119`) | LangGraph |
| Observability | `RunResult` step records and metadata; Python `logging` | LangSmith |
| Vector store | ChromaDB persistent client at `data/rag/chroma` (`backend/app/rag/store.py:28-29`) | LlamaIndex |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (`backend/app/rag/embeddings/sentence.py:18`); FinBERT and a fake hash provider also exist | — |
| Sentiment | FinBERT `ProsusAI/finbert`, run offline in `backend/jobs/news_finbert.py` | — |
| Quant | `decimal.Decimal` and `int` arithmetic, YAML parameters (`backend/app/quant/`) | numpy, scipy, cvxpy (listed, not used by the allocation path) |
| Storage | Parquet (pyarrow) on Hugging Face Hub + local `data/` folder; JSON run files | **PostgreSQL, SQLAlchemy, Alembic** (listed only) |
| Scheduling | GitHub Actions cron (`.github/workflows/*.yml`) | APScheduler (listed only) |
| Frontend | Next.js 15 App Router, React 19, TypeScript, Tailwind, lucide-react, react-globe.gl (`frontend/package.json`) | `recharts` listed; `openapi-typescript` generated `types/api.generated.ts` on branch `feature/frontend-integration`, not yet merged |
| Data sources | SBP EasyData API, World Bank API and Pink Sheet, NY Fed, US Treasury, Federal Reserve H.10, PSX via the pyPSX SDK, RSS feeds of seven Pakistani publishers, GDELT, Aaj, The Nation sitemaps | NewsAPI, FRED (replaced, ADR-0007), PSX filings |

---

## C. Component inventory

Canonical names, used unchanged in every diagram, are in **bold**.

| Component | Responsibility | Key source files | Depends on | Inputs → outputs | Status |
|---|---|---|---|---|---|
| **Web Frontend** | Landing page and investor workspace: overview, create portfolio, portfolio, analysis, audit trail, run inspector | `frontend/src/app/**/page.tsx`, `frontend/src/components/app-shell.tsx`, `frontend/src/lib/demo-data.ts` | Advisor API, from the create page (branch `feature/frontend-integration`, not yet merged) | questionnaire → `POST /api/v1/runs` → analysis page renders the `RunResult`; other pages render `demo-data.ts` | Partial (connected on the branch; four pages demo data) |
| **Advisor API** | HTTP transport: health check and run creation; CORS; validates the request | `backend/app/main.py`, `backend/app/api/routes.py`, `backend/app/api/schemas.py` | Pipeline Composition, Pipeline Orchestrator | `CreateRunRequest` → `RunResult` JSON, or 422 / 501 / 503 | Implemented |
| **Pipeline Composition** | Composition root. Builds the real agents, the retriever, the news evidence and the universe for one request. Seals the investor answers | `backend/app/orchestration/composition.py:120-235`, `investor.py` | all agents, Retrieval Service, Data Readers, Universe File, `.env` | `(as_of_date, QuestionnaireRequest)` → `Pipeline` | Implemented (new portfolios only) |
| **Pipeline Orchestrator** | Runs the five steps in order (Macro and Sector in parallel). Records each step's status and stops at the first failure | `backend/app/orchestration/pipeline.py:72-177`, `state.py` | the `Pipeline` callables | `Pipeline`, `as_of_date` → `RunResult` | Implemented |
| **Risk Profiler** | Rule-based scoring of willingness and capacity → risk level and hard limits. Sees the questionnaire (Rule 1) | `backend/app/agents/risk_profiler.py:117-224` | none | `RiskProfilerInput` → `RiskProfilerOutput` (`RiskConstraints`) | Implemented |
| **Macro Agent** | LLM view of the macro economy: stance, findings, sector views, overall view. Every claim is checked by the Claim Checker | `backend/app/agents/macro.py:277-370`, prompt `prompts/macro_v2.md` | Groq LLM API, Claim Checker | `MacroAgentInput` → `MacroAgentOutput` | Implemented |
| **Sector Agent** | LLM view of six PSX sectors from the company list and point-in-time news. Rejects citations not supplied for that sector | `backend/app/agents/sector.py:119-260` (inline system prompt) | Groq LLM API | `SectorAgentInput` → `SectorAgentOutput` | Implemented (no prices or fundamentals supplied) |
| **Debate Agent** | Up to three rounds on the disputed propositions. Checks the protocol and re-prompts once. Resolves a proposition only when final stances agree | `backend/app/agents/debate.py:169-551`, prompt `prompts/debate_side_v1.md` | Groq LLM API | `DebateInput` → `DebateOutput` (with `unresolved`) | Implemented |
| **Portfolio Constructor** | Calls the Quant Engine for weights and the tie-break. Asks the LLM for prose once and guards every prose field (falls back to deterministic text) | `backend/app/agents/portfolio_constructor.py:138-374`, prompt `prompts/portfolio_constructor_v1.md` | Quant Engine, Groq LLM API, Universe File | `PortfolioConstructorInput` + `PortfolioBuildContext` → `PortfolioConstructorOutput` | Implemented (new mode via API; rebalance only via script) |
| **Quant Engine** | Deterministic tie-break, allocation in basis points, caps and spill, portfolio output, audit trail; rebalance solver; metrics | `backend/app/quant/allocation.py`, `portfolio_output.py`, `constraint_solver.py`, `universe.py`, `params.py`, `metrics.py`, `selection.py`, `board_lots.py`, `params/*.yaml` | Universe File | constraints + debate → `AllocationResult` → output | Implemented (`metrics` and `selection` not on the run path) |
| **Claim Checker** | Extracts numeric, attributed and qualitative claims. Verifies them against the run's passages. Blocks unmatched hard claims (`block` mode) or only logs them (`log_only`) | `backend/app/grounding/claim_extractor.py`, `verifier.py`, `enforcement.py:133-235`, `registry.py`, `models.py` | none | `AgentText[]` + passages → `EnforcementResult` | Implemented for the Macro Agent only |
| **Retrieval Service** | Embeds the query and returns the top-k SBP passages published before the as-of date | `backend/app/rag/retrievers.py:63-141`, `store.py`, `embeddings/*` | Vector Index, sentence-transformers model | query, k, as_of → `RetrievalResult` | Implemented |
| **Data Readers** | Point-in-time readers: macro indicators from local Parquet; news tags from HF (`hf_hub_download`) filtered to a 30-day window | `backend/app/data/macro_indicators.py:56`, `backend/app/data/news.py:87-216` | Local Data Store, HF Dataset Hub | as_of → indicators + citations; news items + citations | Implemented |
| **Ingestion Jobs** | One loader per source: fetch, keep raw, normalise, validate, write manifest, upload to the HF stream folder | `backend/jobs/*.py`, `backend/jobs/common.py`, `backend/jobs/config/*.yaml`, `backend/data_manifests/*.json` | Data Publishers, HF Dataset Hub | source responses → raw / processed Parquet + manifest | Implemented |
| **Index Builder** | Builds the Chroma `macro_sbp` namespace from SBP chunks | `backend/jobs/rag_build.py`, `backend/app/rag/ingest/sbp_chunks.py` | Local Data Store, Vector Index | `chunks.parquet` → Chroma collection + `BuildReport` | Implemented |
| **Universe File** | Versioned list of the investable stocks (18 + CASH, plus historical ENGRO) | `backend/universe/psx_v1.yaml`, `backend/app/quant/universe.py` | none | — | Implemented |
| **Demo Runner** | CLI that runs the same pipeline and can save the `RunResult` (`--out`) | `backend/scripts/run_pipeline_demo.py` | Pipeline Orchestrator | args → console trace + JSON file | Implemented |

Data stores:

| Store | Kind | Location | Written by | Read by |
|---|---|---|---|---|
| **HF Dataset Hub** | External, private Hugging Face dataset repo of Parquet/CSV/JSON | `fyp-psx-advisor/fyp-data`: `company/`, `macro/`, `news/`, `pipeline_runs/` | Ingestion Jobs (each only under its own stream: `backend/jobs/common.py:528-557`); `pipeline_runs/` by manual upload | Data Readers (news tags); developers download macro files |
| **Local Data Store** | Files on the developer machine (gitignored) | `data/` (`data/README.md`) | Ingestion Jobs; manual download | Data Readers (`data/macro/*/processed/*.parquet`), Index Builder |
| **Vector Index** | ChromaDB persistent collection | `data/rag/chroma`, namespace `macro_sbp` | Index Builder | Retrieval Service |
| **Run Records** | JSON files of `RunResult` | written by Demo Runner `--out`; copies in HF `pipeline_runs/` | Demo Runner | developers (analysis) |

The API does not persist runs. A run exists only in the HTTP response.

---

## D. Database inventory

**There is no database management system in the implementation.** There are
no ORM models, migrations, SQL files or connection strings.
SQLAlchemy, Alembic and psycopg appear only in `backend/requirements.txt`.
PostgreSQL and the audit-trail table appear only in `CLAUDE.md` (Rule 7,
"Tech stack"), `docs/specs.md` and `docs/plan.md`.

The persistent data model is file-based. These are the logical entities, by
store.

### D.1 Reference data (git)

| Entity | Key | Attributes | Relationships |
|---|---|---|---|
| Universe (`psx_v1.yaml`) | `version` = `psx_v1` | — | has 1..* Company, 1 Cash line |
| Company | `ticker` | name, sector, board_lot (null), listed_from (null), listed_to (null), data_available | belongs to 1 Sector; `historical_companies` holds ENGRO |
| Sector | name (6 values: `backend/app/schemas/market_view.py:12-19`) | — | has 1..* Company |

### D.2 Company stream (`company/` on HF; owner Falah)

Models are in `backend/jobs/company_schemas.py`.

| Entity | Key | Main attributes | FK-like links |
|---|---|---|---|
| DailyOHLCV | (ticker, trade_date) | open, high, low, close, volume, currency, adjusted_close (always null), dividend, source*, fetched_at | ticker → Company |
| CorporateAction | (ticker, action_type, ex_date, provider_fields) | announcement/ex/record/payment dates, published_at (null), amount_per_share, ratios, provider factors | ticker → Company |
| CompanyFundamental | (ticker, statement_type, source_item, period_label) | metric, value, period_start/end, report_date, basis | ticker → Company |
| SectorMappingRow | ticker | universe_version, name, sector, source | ticker → Company |

### D.3 Macro stream (`macro/<dataset>/` on HF; owner Mahrukh)

Each series dataset has its own processed Parquet. The common shape is:

- key `(series_key, observation_date)`
- `value`, `unit`, `observation_status`
- `published_at`, `published_at_basis`, `source_endpoint`, `fetched_at`,
  `raw_file`, `run_id`

The datasets are policy_rate, tbill_auctions, inflation, fx, reserves,
money_supply, us_effr, us_treasury_yields, us_dollar_index, worldbank_wdi
(key on `observation_year`) and brent (key on `period`). Sources:
`backend/jobs/macro_*.py`.

SBP documents (`backend/jobs/macro_sbp_documents.py:163-222`):

- **SbpChunk**: key `chunk_id`. Attributes doc_id, doc_type, event_date,
  published_at, pdf_page, section_heading, text, file_sha256 and others.
- **SbpDecision**: key doc_id. Attributes decision, rate_after, change_bps.
- `doc_id = "<doc_type>:<event_date>"`.

### D.4 News stream (`news/` on HF; owner Maryam)

All news datasets share `article_id = sha256(canonical_url)[:16]`
(`backend/jobs/news_common.py:57-58`).

| Entity | Key | Source job |
|---|---|---|
| RssArticle (+ RssIndex) | article_id | `news_rss.py` (hourly) |
| GdeltArticle, GdeltWindow | article_id; (query_sha, window_start) | `news_gdelt.py` (nightly) |
| GdeltFullText | article_id | `news_gdelt_text.py` |
| AajArticle | article_id | `news_aaj_psx.py` |
| NationDay, NationLink, NationArticle | day; article_id | `news_nation_archive.py` |
| FinbertScore | (source_dataset, article_id) | `news_finbert.py` |
| NewsTag | (source_dataset, article_id) | `news_tags.py`; read by `backend/app/data/news.py` |

How they link:

- **FinbertScore**: `(source_dataset, article_id)` → the article row in
  that source dataset.
- **NewsTag**: `(source_dataset, article_id)` → the article row and → its
  FinbertScore. NewsTag also carries `related_tickers` → Company and
  `related_sectors` → Sector.
- **`is_primary`**: one article can appear in several datasets; this flag
  picks one row (`news_tags.py:75-81`).

### D.5 Derived and run data

- **VectorRecord** (Chroma `macro_sbp`):
  - id = chunk_id, document = text.
  - Metadata: `source_id`, `source_name`, `published_at_iso`,
    `published_at_ts`, doc_id, doc_type, event_date, pdf_page,
    file_sha256 (`backend/app/rag/store.py:88-105`;
    `backend/app/rag/ingest/sbp_chunks.py:140-151`).
  - One VectorRecord per SbpChunk.
- **DatasetManifest** (`backend/data_manifests/<stream>_<dataset>.json`):
  - id, stream, dataset, source, fetch_mode, fetched_at, git_commit,
    row_count, files[] {path, bytes, sha256}, hf_path, hf_revision.
  - Sources: `backend/jobs/common.py:691-799`. One per dataset.
- **RunResult** (JSON):
  - Header: run_id (in RunMetadata), status, as_of_date.
  - RunMetadata: git_sha, universe_version, component_versions.
  - 5 StepRecord.
  - Optional outputs: risk_profile, macro, sector, debate, portfolio.
  - The portfolio holds 1..* AllocationLine (exactly one CASH) and 1..*
    AuditTrailEntry (`backend/app/schemas/run.py`,
    `backend/app/schemas/portfolio.py`).

Constraints enforced in code, not by a DBMS:

- `PortfolioConstructorOutput` validator (`backend/app/schemas/portfolio.py:293-457`):
  - weights sum to exactly 100;
  - cash ≥ min_liquidity;
  - equity ≤ max_equity;
  - per-stock and per-sector caps hold;
  - a unique CASH line.
- `MarketView` must cover exactly the six sectors
  (`backend/app/schemas/market_view.py:70-96`).
- No lookahead (`published_at > as_of` is rejected):
  `backend/app/schemas/macro.py:57-81`, `sector.py:95-153`.

---

## E. Actor and use-case inventory

| Actor | Kind | Evidence |
|---|---|---|
| **Retail Investor** | Primary human user | `docs/proposal.md`; `frontend/src/app/app/create/page.tsx`. The UI shows a hard-coded "Demo investor" (`app-shell.tsx:26`) |
| **Research Developer** (team member) | Runs the demo, ingestion jobs and the index build; reads run records | `backend/scripts/*.py`, `backend/jobs/*.py`; frontend "DEVELOPER" nav (`app-shell.tsx:22-23`) |
| **GitHub Actions Scheduler** | System actor, time-triggered | `.github/workflows/news_rss_hourly.yml:19` (`23 * * * *`), `news_gdelt_backfill.yml:22` (`41 21 * * *`) |
| **Groq LLM API** | External system | `base_url="https://api.groq.com/openai/v1"` in each agent |
| **HF Dataset Hub** | External system and data store | `backend/jobs/common.py:85`, `backend/app/data/news.py:41-42` |
| **Data Publishers** | External systems | SBP EasyData, World Bank, NY Fed, US Treasury, Federal Reserve, pyPSX, RSS publishers, GDELT, Aaj, The Nation (`backend/jobs/*.py`) |

| ID | Use case | Actor | Status | Evidence |
|---|---|---|---|---|
| UC-01 | Request a new-portfolio recommendation | Investor (via API client) | Implemented (API); UI connected on branch `feature/frontend-integration`, not yet merged | `routes.py:30-83`; `create/page.tsx` `submit()` |
| UC-02 | Complete the risk questionnaire | Investor | Partial: the UI form exists, but its answers are not submitted | `create/page.tsx` |
| UC-03 | Rebalance existing holdings | Investor | Partial: the Constructor and solver support it; the API returns 501 | `routes.py:43-54`; `portfolio_constructor.py:219-264` |
| UC-04 | View allocation and rationale | Investor | Implemented on branch `feature/frontend-integration`, not yet merged: the analysis page shows the allocation table and rationales; `portfolio/page.tsx` still shows demo data | `analysis/page.tsx`, `portfolio/page.tsx` |
| UC-05 | Inspect debate and audit trail | Investor | Partial: the analysis page shows debate arguments and audit entries (branch `feature/frontend-integration`, not yet merged); `audit/page.tsx` is still illustrative | `analysis/page.tsx`, `audit/page.tsx` |
| UC-06 | Check API health | API client | Implemented | `routes.py:21-27` |
| UC-07 | Run the pipeline from the CLI and save the run | Research Developer | Implemented | `scripts/run_pipeline_demo.py` |
| UC-08 | Ingest a dataset | Research Developer / Scheduler | Implemented | `backend/jobs/*.py`, workflows |
| UC-09 | Build the SBP retrieval index | Research Developer | Implemented | `backend/jobs/rag_build.py` |
| UC-10 | Inspect runs in the run inspector | Research Developer | Planned (placeholder page) | `frontend/src/app/app/runs/page.tsx` |
| UC-11 | Sign in | Investor | **Not implemented**: "Sign in" links straight to `/app` | `frontend/src/app/page.tsx:8` |
| UC-12 | Live agent trace (SSE), run history, PDF export | Investor | Planned | no route; disabled "Export PDF" button |

There is no authentication or authorization. CORS allows an
`Authorization` header (`main.py:42`), but nothing reads it.

---

## F. Workflow inventory

| ID | Workflow | Files involved | Notes |
|---|---|---|---|
| WF-1 | API request → run | `api/routes.py` → `orchestration/composition.py:build_pipeline` → `orchestration/pipeline.py:run_pipeline` | Synchronous route; FastAPI threadpool. 501 for rebalance, 503 if composition fails, 422 on validation |
| WF-2 | Pipeline execution | `pipeline.py:108-177` | Order risk_profiler → (macro ∥ sector) → debate → portfolio_constructor. First failure stops the run; later steps are recorded `skipped` |
| WF-3 | Macro input and analysis | `composition.py:74-117` (12 required series, `MACRO_RETRIEVAL_K = 3`) → `rag/retrievers.py` → `agents/macro.py:run` → `grounding/enforcement.py:enforce` | Missing series or citation → ValueError → step failed |
| WF-4 | Sector input and analysis | `composition.py:150-194` (news tags downloaded at composition time, `NEWS_PER_SECTOR = 2`) → `agents/sector.py:run` | Citation outside a sector's evidence → `SectorAgentError` |
| WF-5 | Debate | `agents/debate.py:207-551` | No disputes → 1 synthetic round. Otherwise 3 rounds × 2 sides. A protocol violation gets one re-prompt; a second violation is recorded as a warning |
| WF-6 | Portfolio construction | `agents/portfolio_constructor.py:201-374`, `quant/allocation.py:82-200`, `quant/portfolio_output.py:50` | Tie-break → ceiling → budget → tilt → caps/spill → split → basis points; then one prose call with per-field guard |
| WF-7 | Risk profiling | `agents/risk_profiler.py:117-224` | willingness (0–6) and capacity (0–6) → lower level; beginner cap; 7 behavioural flags; limit table |
| WF-8 | Claim enforcement | `grounding/claim_extractor.py:229`, `verifier.py:55`, `enforcement.py:133` | numeric/attributed + unmatched → blocked (removed in `block` mode) |
| WF-9 | Hourly news archive | `.github/workflows/news_rss_hourly.yml` → `jobs/news_rss.py` → HF `news/rss/` | Robots-aware, rate-limited HTTP (`jobs/common.py:425-520`) |
| WF-10 | Macro / company ingestion | `jobs/macro_*.py` via `jobs/easydata.py:649-721`; `jobs/company_ingest.py` | raw → interim → processed → manifest → HF commit |
| WF-11 | News enrichment | `jobs/news_finbert.py` → `jobs/news_tags.py` → `news/tags/tags-v1/tags.parquet` | Offline FinBERT; the tags file is the Sector Agent's news source |
| WF-12 | Index build | `jobs/rag_build.py` → `rag/store.py:190` | Drops and rebuilds the collection; chunks with a null `published_at` are stored but never retrievable |

---

## G. Deployment inventory

**Confirmed by configuration:**

| Node | Runs | Evidence |
|---|---|---|
| Developer workstation | Uvicorn serving `app.main:app` (`--reload`, default port) | `backend/API_IMPLEMENTATION_NOTES.md:49-56` |
| Developer workstation | Next.js dev server, `http://localhost:3000` (CORS default) | `frontend/package.json` `dev`; `backend/app/main.py:23` |
| Developer workstation | Local `data/` folder and Chroma store; repo-root `.env` (secrets; never printed) | `composition.py:136-137`; `rag/store.py:29` |
| GitHub-hosted runner (`ubuntu-latest`, Python 3.12) | `jobs.news_rss` hourly, `jobs.news_gdelt` nightly; secret `HF_TOKEN` | `.github/workflows/*.yml` |
| Groq Cloud (external) | OpenAI-compatible chat completions over HTTPS | agent `from_groq_env` methods |
| Hugging Face Hub (external) | Private dataset repository over HTTPS | `jobs/common.py:85` |

**Not present:** Dockerfile, compose file, cloud hosting configuration
(Vercel, Render, Fly or any VM), CI test workflow, reverse proxy, TLS
termination for the API, or a database server. Any production deployment
is therefore **proposed**, not implemented. The deployment diagram shows
only the confirmed topology.

---

## H. Uncertainties and missing information

1. **Production hosting.** No target platform is chosen anywhere in the
   repository.
2. **Database.** CLAUDE.md commits to PostgreSQL and an append-only
   audit-trail table with a hash chain (Rule 7), but no schema is defined.
   No ERD for it can be drawn without inventing tables, so none is drawn.
3. **Frontend ↔ API contract.** On branch `feature/frontend-integration` (commit `646287c`, not yet merged) the frontend
   types are generated from the API's OpenAPI schema and the create page
   calls `POST /api/v1/runs`. There is no SSE live trace and no endpoint to
   fetch a past run.
4. **Uvicorn port.** Not set explicitly. The command implies Uvicorn's
   default, 8000.
5. **Physical Parquet types** of Decimal fields in company data are not
   pinned in code.
6. **Who runs `rag_build` and how often** is not stated.
7. **Sector Agent prompt** is an inline string, not a versioned prompt file,
   so its version is not recorded in `component_versions`
   (`composition.py:223-234` records no sector entry).

---

## I. Discrepancies between documentation and implementation

| # | Documentation says | Code shows | Evidence |
|---|---|---|---|
| 1 | CLAUDE.md / AGENTS.md "Repository status": no agents, quant, schemas or frontend yet | All exist and run | `backend/app/*`, `frontend/src/*` |
| 2 | PostgreSQL + SQLAlchemy + Alembic, audit table with hash chain | No database; audit trail lives only in the `RunResult` JSON | `requirements.txt` only |
| 3 | LangGraph orchestration, LangSmith tracing, LlamaIndex RAG | Plain Python, no tracing, custom Chroma code | no imports |
| 4 | Live agent trace over SSE | `on_event` callback used by the CLI only | `pipeline.py:76-86` |
| 5 | Facilitator holds the constraints and breaks ties (CLAUDE.md agent table) | Debate sees market outputs only; quant breaks ties inside the Constructor (ADR-0006, still *Proposed*) | `pipeline.py:135-149`; `quant/allocation.py:102` |
| 6 | Every agent's claims are checked (Rule 2) | Only Macro output is checked | `agents/macro.py:357-364` |
| 7 | Frontend says Macro, Debate and Constructor are "Planned" | All are implemented. On branch `feature/frontend-integration` (not yet merged) the analysis page shows each step's real status, but the overview page still says "Planned" | `frontend/src/lib/demo-data.ts:15-18` |
| 8 | Run inspector cites `GET /api/runs/{run_id}` | Only `GET /api/v1/health` and `POST /api/v1/runs` exist | `runs/page.tsx`; `routes.py` |
| 9 | 501 message: the Constructor does not run the rebalance solver | The Constructor does; the API and composition are not wired | `routes.py:49-51`; `portfolio_constructor.py:219-264` |
| 10 | `main.py` comment: `/health` is degraded until a factory is registered | A factory is always registered | `main.py:48-51` |
| 11 | Frontend types generated from OpenAPI | Hand-written `frontend/src/types/ui.ts`. Fixed on branch `feature/frontend-integration`, not yet merged (`types/api.generated.ts`) | — |
| 12 | Cycle time about 45 s (FR-11, NFR-01) | 4 min 16 s to 5 min 6 s measured | `docs/maryam-components.md` |
| 13 | Risk metrics (Sharpe, volatility) in the output (FR-13) | `metrics=None` with a warning: prices are unadjusted | `quant/portfolio_output.py:39, 139` |
| 14 | `data/README.md` paths for corporate actions and fundamentals | Written to `data/corporate_actions/normalized/…` and `data/fundamentals/normalized/…` | `jobs/company_aux_ingest.py:424-431` |
| 15 | ADR-0005 "Proposed" (CLAUDE.md) | ADR file says Withdrawn 2026-11-30 | `docs/adr/0005-…md:3` |
| 16 | Rule 1: the Portfolio Constructor never sees the capital amount | The investable capital reaches the Constructor through `PortfolioBuildContext.investable_capital_pkr` and is returned as `portfolio.total_portfolio_value_pkr` (needed for PKR amounts) | `orchestration/composition.py` (`build_context`); `quant/portfolio_output.py:85, 136` |

---

## J. Traceability of the main architectural claims

| Claim | Evidence |
|---|---|
| Market agents never see the profile | `orchestration/state.py:34-37` (`MarketAgentView` has only `as_of_date`); `pipeline.py:117-123`; `tests/isolation/test_profile_isolation.py` |
| Risk Profiler runs first, then Macro ∥ Sector | `pipeline.py:115-131` |
| Debate receives Macro and Sector outputs only | `pipeline.py:135-138`; `schemas/debate.py:18-41` |
| Tie-break = side with less stock exposure | `quant/allocation.py:45-46, 102-135` |
| Quant has no LLM imports | `tests/determinism/test_quant_imports.py` |
| One prose call, per-field fallback | `portfolio_constructor.py:268-357` |
| Claim enforcement modes `block` / `log_only` | `grounding/enforcement.py:49-67` |
| Point-in-time retrieval | `rag/retrievers.py:86-99` (cutoff; rejects passages after `as_of`) |
| News window 30 days before the as-of day (PKT) | `data/news.py:112-170` |
| Run record fields | `schemas/run.py:30-63`; `pipeline.py:156-177` |
| HF write guard per stream | `jobs/common.py:528-557` |
| Frontend connected (branch only) | `create/page.tsx` `submit()`; `analysis/page.tsx` (reads `sessionStorage`); `lib/api.ts`; branch `feature/frontend-integration` (commit `646287c`, not yet merged) |

---

## K. Diagram inventory (Stage 2)

Full mapping with evidence and status: `docs/sds/diagram-index.md`.

| 01 | System-level architecture | Architecture | Draw |
| 02 | Software architecture | Layer stack | Draw |
| 03 | Deployment (confirmed topology) | Deployment | Draw; no proposed hosting invented |
| 04 | ER / data model | ER | Draw as **file-based logical model**: overview + 4 detail diagrams (company, macro/SBP, news, run record), each within the 8-entity budget |
| 05 | Class diagrams | UML class | 3 diagrams of at most 7 classes each: orchestration, agents, API layer (the claim-checker and retrieval class diagrams were removed as covered by 13c and 13b) |
| 06 | DFD level 0 | Data flow (Gane–Sarson notation) | Draw |
| 07 | DFD level 1 | Data flow (Gane–Sarson notation) | Split into 07a data preparation (processes 1–3) and 07b recommendation run (processes 4–8) to stay within 9 nodes; balanced with level 0 |
| 08 | Sequence diagrams | Sequence | 6 use cases: API run, pipeline step order, macro analysis, sector analysis, debate, construction (the hourly news-ingestion sequence was removed as covered by 07a and 13a) |
| 09 | State machines | State machine | 2 with real state in code: run/step lifecycle, debate proposition |
| 10 | Activity diagrams | Flowchart / swimlane | 3: end-to-end run (swimlane), risk profiling, allocation (debate round validation was removed as covered by 08e and 09b) |
| 11 | Screen navigation | Flowchart | Draw from the actual routes |
| 12 | UI design | Screenshots of the running frontend | 11 screenshots of the 7 screens (three wizard steps, three analysis sections); they replaced the earlier lo-fi wireframes on 2026-12-06 |
| 13 | Domain-specific | Data flow / flowchart / architecture | Ingestion pipeline, RAG index and retrieval, claim enforcement, profile-isolation boundary |

Not drawn, with reasons:

- **ML model training.** No model is trained: the LLM is hosted by Groq,
  and FinBERT and MiniLM are pretrained and used for inference only.
- **Proposed PostgreSQL schema.** It is not defined anywhere, and you chose
  to show the actual data model only.
- **Authentication flow.** There is none.
