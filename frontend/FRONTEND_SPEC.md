# Frontend specification — NAME

**Project:** Multi-Agent Financial Advisor for Pakistan's Retail Investors  
**Repository reviewed:** `falahhilal/Multi-Agent-Financial-Advisor`  
**Branch reviewed:** `main`  
**Latest commit visible at review:** `1204a5bf68abf2f979b40e7b01988043b1a9764e` (29 Nov 2026)  
**Frontend status:** implemented as a standalone UI package; backend integration is pending API/orchestration work.

## 1. Approved visual direction

- Temporary product wordmark: `NAME` (literal placeholder; do not invent a final brand name).
- Hybrid visual language: midnight-navy editorial landing page + light warm-white workspace.
- Palette:
  - Midnight navy `#09182B` / deep surface `#10243A`.
  - Soft white `#F1F2EF` for map geography and light surfaces.
  - Muted champagne gold `#B69A68` for Pakistan/Kashmir highlight and restrained accents.
  - Antique gold `#D8C9A8` for secondary details.
  - Warm paper `#F4F3EF` for workspace background.
- No green accent colour, bright metallic gold, neon glow, purple gradients, or crypto-exchange styling.
- Landing hero: dark navy, refined typography, globe, restrained data callouts.
- Globe: navy ocean/background, other countries soft white, Pakistan plus the Kashmir region in muted gold with a restrained outline/atmosphere. Kashmir overlay is a stylised product-coverage illustration, not a legal boundary depiction.
- Dashboard: fixed left sidebar + top bar, light surfaces, compact cards, clear hierarchy.
- Responsive layout for desktop, tablet and mobile.
- The globe uses a client-side `react-globe.gl` component and the `world-atlas` country dataset, plus a separate stylised Kashmir-region polygon overlay.

## 2. Product flow

1. Public landing page.
2. Workspace / overview.
3. Create portfolio: choose `new` or `rebalance`.
4. Investor questionnaire: risk tolerance, time horizon, investment goal, experience, maximum acceptable loss, liquidity need and reaction to a 20% loss.
5. Investment details: capital amount; existing PSX holdings for rebalance.
6. Review answers.
7. Analysis & debate screen.
8. Portfolio allocation and holding actions.
9. Audit trail with expandable steps and evidence slots.
10. Developer run inspector placeholder.

## 3. Navigation

- Overview
- Create portfolio
- My portfolio
- Analysis & debate
- Audit trail
- Developer: Run inspector

## 4. Repository findings used for implementation

The GitHub repository metadata confirms `main` as the default branch. Latest visible commits include the Falah sector-agent worklog (`1204a5b`), Sector Agent merge (`e0f48d8`) and Risk Profiler merge (`dc04460`). The checked repository has no open PRs at review time.

Reviewed project sources and contracts:

- `docs/proposal.md`: five-agent PSX advisory scope, user onboarding, portfolio recommendation, audit trail, recommendation-only boundary.
- `docs/plan.md`: frontend is Step 9, after orchestration and FastAPI API (Step 7/8); FastAPI is used and Django is dropped.
- `docs/specs.md`: Next.js App Router + TypeScript + Tailwind; generated types from backend OpenAPI; SSE agent trace; `/runs` inspector; no trade execution.
- `AGENTS.md`: research-first, profile isolation, validated schemas, deterministic quant, append-only audit trail, secrets handling, no live trading, no fabricated universe.
- `backend/app/schemas/risk_profiler.py`: questionnaire values and portfolio mode; `new` requires positive capital; `rebalance` requires existing holdings; duplicate tickers rejected.
- `backend/app/schemas/sector.py`, `macro.py`, `debate.py`, `portfolio.py`, `market_view.py`: sector/macro/debate/portfolio response structures, six PSX sectors, citations, allocation constraints, mandatory CASH allocation and audit records.
- `backend/app/agents/risk_profiler.py`: deterministic risk profiling rules and hard limits.
- `backend/universe/psx_v1.yaml`: 18-stock universe plus CASH. Current active tickers: HBL, UBL, MEBL, OGDC, PPL, MARI, LUCK, DGKC, MLCF, FFC, EFERT, FATIMA, SYS, TRG, NETSOL, NCL, NML, GATM.
- `backend/requirements.txt`: FastAPI, Uvicorn, SSE Starlette, Pydantic v2, SQLAlchemy, etc. are planned/declared backend dependencies.

The repository's current `AGENTS.md` explicitly says the frontend, API, orchestration and several other packages are planned rather than completed. The checked `main` branch currently contains Risk Profiler and Sector Agent implementation, but no complete five-agent orchestrator, no portfolio constructor/quant implementation, and no frontend API contract/OpenAPI document. This package respects that status.

## 5. Demo data policy

`src/lib/demo-data.ts` contains UI-only illustrative examples. The sample weights and values are **not** market data, not an agent result and not an investment recommendation. The Sector Agent demo script checked on `main` labels its company inputs as fictional synthetic data; the UI therefore labels its agent status as demo and explicitly warns that the example is synthetic.

No UI fixture should be represented as live PSX data. Replace the demo adapter only after the backend API returns validated Pydantic outputs.

## 6. Backend integration contract to complete later

These are integration capabilities required by the product flow, not routes confirmed to exist today:

- `POST` onboarding / portfolio analysis request accepting the current `InvestorQuestionnaire` contract.
- An SSE stream for run progress and agent events, with no questionnaire or private investor profile forwarded to Macro/Sector agents.
- A run result endpoint returning validated `PortfolioConstructorOutput` once implemented.
- A run/audit read endpoint returning run metadata, agent trace, source citations and append-only audit entries.
- A health/readiness endpoint for UI connection status.

When FastAPI endpoints exist, generate TypeScript types from `/openapi.json` using `openapi-typescript`; do not hand-maintain duplicate backend contracts. The current frontend `src/types/ui.ts` contains presentation-only view models, not a substitute for Pydantic contracts.

## 7. Security and product boundaries

- No secrets in client-side source. Public environment variables must never contain API keys.
- Do not send questionnaire answers to Macro or Sector.
- No user financial profile in market-agent prompts or market-agent logs.
- No broker connection, order placement or trade execution.
- Display educational-use and non-SECP-licensed status.
- Keep synthetic test/demo data only.

## 8. Run commands

```powershell
Copy-Item .env.example .env.local
npm install
npm run dev
npm run typecheck
npm run build
```

## 9. Remaining backend dependencies

- Macro Agent implementation and validated output.
- Debate Facilitator implementation and three-round orchestration.
- Portfolio Constructor and deterministic quant/selection/allocation.
- Central typed orchestration/state machine.
- FastAPI routes, SSE trace, persistence and OpenAPI schema.
- Append-only audit trail persistence and source-citation resolution.
