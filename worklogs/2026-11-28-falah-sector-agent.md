# Session 2026-11-28 — Macro Contract Refinement and Sector Agent

**Who:** Falah Hilal (implementation, tests and documentation); ChatGPT (technical assistance)
**Span:** 2026-11-28 to 2026-11-29

## Decisions taken

- Added explicit passage references to Macro findings following Mahrukh's review request. A finding may identify the retrieved passages supporting it; passage references must resolve against the passages supplied to the Macro Agent.
- Kept the Sector Agent profile-blind. It receives company evidence and explicitly linked news evidence, and produces the shared six-sector `MarketView`; it does not receive investor risk constraints or make stock-allocation decisions.
- Kept the Sector Agent's first demonstration on synthetic evidence. The demo is intended to validate the agent interface and structured output, not to represent live PSX market advice.
- Kept portfolio weights, PKR allocations and risk calculations outside the LLM, in deterministic Python logic, consistent with the shared contracts.

## Work done

### Macro schema refinement — 2026-11-28

- Updated `backend/app/schemas/macro.py` to add `passage_ids` to `MacroFinding`.
- Added regression coverage in `backend/tests/agents/test_agent_schemas.py` for passage references and their validation against the retrieved passages supplied to the Macro Agent.
- Updated `docs/agent-contracts.md` to document the passage-reference contract.
- Committed as `70a65337bb46d1ebf8699247e91e50eb17eb4486` (`feat(contracts): add passage references to macro findings`).

### Sector Analysis Agent — 2026-11-28 to 2026-11-29

- Implemented `SectorAnalysisAgent` in `backend/app/agents/sector.py`, using Groq through the OpenAI-compatible LangChain client.
- Added structured six-sector analysis using the shared `SectorAgentInput` and `SectorAgentOutput` contracts and the common `MarketView`.
- Added evidence and citation validation so the agent can only cite supplied evidence. News is considered only when explicitly linked to a company or sector.
- Added safeguards for limited or synthetic evidence, including warnings and conservative confidence handling. The agent does not invent missing evidence, use undated fundamentals, receive investor profiles, select individual stocks or calculate portfolio allocations.
- Extended `backend/app/schemas/sector.py` with dated one-day price-change fields and validation requiring the observation date and measurement period when a price change is supplied.
- Added `backend/tests/agents/test_sector_agent.py` and expanded `backend/tests/agents/test_agent_schemas.py` to cover Sector Agent behaviour and schema validation.
- Added `backend/scripts/run_sector_agent_demo.py`, which runs a six-sector demonstration using synthetic company snapshots and source evidence.
- Updated `docs/agent-contracts.md`, `.env.example` and `.gitignore` for the new agent, configuration and test-temp handling.
- Ran the Sector Agent demo successfully on 2026-11-29 using the configured Groq model. It returned a structured six-sector result with limited-evidence warnings; this confirms the standalone agent path, not a live-market recommendation.
- Sector Agent focused tests: **8 passed, 1 warning**. Full backend test suite: **611 passed, 1 warning**.
- Opened PR #19, `feat(sector-agent): add Groq-powered sector analysis`, and merged it into `main` by squash on 2026-11-29. Merge commit: `e0f48d8a42ec4cd4dfbab7925a60fd510380edd2`.

## Problems found

- The Sector Agent currently runs independently through its callable interface and standalone demo. It is not yet connected to a central five-agent orchestrator.
- The demo uses synthetic evidence and must not be presented as a live PSX analysis.
- The FastAPI recommendation endpoint, frontend application and frontend-backend connection are not yet implemented.
- Full end-to-end handoffs between Risk Profiler, Macro, Sector, Debate and Portfolio Constructor remain outstanding.

## Still open

- Implement the remaining Macro, Debate and Portfolio Constructor agent workflows and align them with the shared Pydantic contracts.
- Agree on ownership and implement the five-agent orchestration: Risk Profiler first, Macro and Sector in parallel, Debate next, and Portfolio Constructor/quant last.
- Implement the backend API endpoints required by the frontend and connect the frontend to those endpoints.
- Build the frontend onboarding flow and recommendation/results screens.
- Run integration tests for agent handoffs and an end-to-end synthetic-profile recommendation.
- Continue the deferred company-data quality and point-in-time validation work before relying on historical data for backtesting.

## Next session should

1. Sync the local repository with the latest `main` and confirm the merged Sector Agent is available locally.
2. Agree with the team on ownership of orchestration and backend API work.
3. Begin the FYP-I frontend and plan its API connection around the agreed backend request/response contract.
