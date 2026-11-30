# Session 2026-11-30 — Debate Agent and central orchestration

**Who:** Maryam Asif

Integration split proposed by Maryam on 2026-11-29, after Falah offered to
take the frontend integration: Maryam the central orchestration, Mahrukh the
backend API, Falah the frontend integration, end-to-end testing per layer.
Not yet confirmed by Falah and Mahrukh. Submission is on 2026-12-05.
Previous worklog: [2026-11-29-maryam-risk-profiler.md](2026-11-29-maryam-risk-profiler.md).

## Decisions taken

All by Maryam; open to team review.

1. **The debate is run by code; the model only writes each side's
   arguments.** Only propositions the Macro and Sector views disagree on are
   debated (six sectors plus the overall view). Round 1 positions, round 2
   forced rebuttals with one re-prompt for a violation, round 3 final stances
   with updated confidence; three rounds at most.
2. **A proposition is resolved only when both final stances agree.** Other
   sectors go to `unresolved_sectors` (with a `neutral` placeholder) for
   quant's tie-breaker, as ADR-0006 (Proposed) describes. Confidences are
   averaged by code.
3. **Each side may cite only its own agent's sources**; the debate adds no
   data.
4. **The Debate uses the same model set-up as the Sector Agent** (Groq via
   the OpenAI-compatible API, `GROQ_MODEL`), injected so tests run offline.
   Prompt versioned in `app/agents/prompts/debate_side_v1.md`.
5. **`DebateArgument` gains optional `topic`, `stance`, `confidence_score`**
   so the debate record shows what was argued and the round-3 confidence.
6. **The pipeline never touches the questionnaire.** Onboarding seals it into
   two zero-argument steps; the market side gets a view holding the date
   only.
7. **`RunResult` (`app/schemas/run.py`) is proposed as the finished-run
   format** for the API and frontend.

## Work done

All by Maryam, on `maryam/debate-agent` and `maryam/orchestration` (stacked):

- `80183d4` `app/agents/debate.py`, prompt file, 9 tests
  (`tests/agents/test_debate_agent.py`); schema fields;
  `docs/agent-contracts.md`.
- `app/orchestration/` (`state.py`, `pipeline.py`, `investor.py`) and
  `app/schemas/run.py`; 8 tests (`tests/orchestration/test_pipeline.py`):
  a full run with the real Risk Profiler and Debate Agent and fake Macro,
  Sector and Constructor; Macro and Sector proven to run in parallel; a
  failed step stops the run; the run record round-trips as JSON; Rule 1
  checks on what the market side and the Debate receive.
- `tests/isolation/test_profile_isolation.py`: `orchestration/investor.py`
  added as the onboarding module allowed to import the questionnaire.
- Checks: `pytest tests` from `backend/`: 632 passed, 8 failed (all in
  `tests/agents/test_sector_agent.py`, failing the same way on `main`;
  see below). ruff, black and mypy `--strict` clean on the new files.

## Problems found

- **Falah's 8 Sector Agent tests fail on `main` in this environment**
  (Pydantic 2.13): the fixtures pass a `MarketView` object where the draft
  model expects `DraftMarketView`. Probably passes on an older Pydantic.
  Not changed here; reported to Falah.
- The contract cannot express an unresolved overall market view; the Debate
  writes `hold` and a warning.
- No real model call has been made yet: there is no Groq key in this
  environment, and the Macro Agent and Portfolio Constructor are not on
  `main` yet.

## Still open

- Team review of ADR-0006, the debate resolution rule and `RunResult`.
- Mahrukh's API to call `run_pipeline` and stream `on_event` step records.
- Plug in the real Macro Agent, Portfolio Constructor and the point-in-time
  input builders when they exist; then a real end-to-end run with Groq.
- FinBERT: Maryam's 60-article spot-check labels; FinBERT PR after that.

## Next session should

1. Open the PR (Debate + orchestration) and ask Falah and Mahrukh to review.
2. Agree `RunResult` with Mahrukh (API) and Falah (frontend).
3. Run the pipeline end to end with the real agents and a Groq key.
