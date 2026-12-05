# Shared Agent Contracts

Status: Draft v2 — proposed for team review.

## Architecture

1. The investor completes the onboarding questionnaire.
2. Risk Profiler receives the questionnaire and produces hard risk constraints.
3. Macro and Sector agents run independently and produce a shared MarketView.
4. Debate receives Macro and Sector outputs only.
5. Debate compares the sector-level market views and returns a final market view.
6. Unresolved sectors are passed to deterministic quant for conservative resolution.
7. Portfolio Constructor receives risk constraints and Debate output.
8. Deterministic quant receives the portfolio build context, risk constraints and final market view.
9. Quant selects individual PSX stocks, calculates allocations, applies constraints and generates audit data.

## Agent responsibilities

| Agent | Input | Output |
|---|---|---|
| Risk Profiler | Investor questionnaire | Risk constraints |
| Macro | Macroeconomic indicators and retrieved passages | Macro stance, findings and MarketView |
| Sector | Company data and news sentiment | Sentiment summary and MarketView |
| Debate | Macro and Sector outputs only | Final MarketView, debate arguments and winning agent |
| Portfolio Constructor | Risk constraints and Debate output | Portfolio explanation |
| Quant | MarketView, risk constraints and PortfolioBuildContext | Stock selection, allocations, metrics and holding actions |

## Important boundaries

- Macro findings may reference supporting retrieved passages through passage_ids. These IDs must resolve against the retrieved passages supplied in MacroAgentInput, which should be retained in the execution audit trace.
- Macro and Sector must never receive investor questionnaire answers or risk constraints.
- Debate must not receive Risk Profiler output or investor constraints.
- Portfolio Constructor must not receive the raw questionnaire, investment capital or existing holdings.
- PortfolioBuildContext is a deterministic quant input and must not be sent to an LLM.
- Debate decides sector-level market views, not individual stock selections.
- Debate arguments may carry `topic` (a sector or `overall`), `stance` and,
  in round 3, `confidence_score`. All three are optional; the Debate Agent
  fills them so each argument shows what was argued and how confident each
  side ended up (added by Maryam, 2026-11-30).
- Debate resolves a proposition only when both sides' round-3 stances agree.
  Every unresolved proposition (sector or `overall`) is listed in
  `unresolved` with Macro's and Sector's final stance, confidence and source
  IDs, for quant's tie-breaker. The market view holds a placeholder for it
  (`neutral` for a sector, `hold` for the overall view), and unresolved
  sectors are also listed in `unresolved_sectors`, which must name the same
  sectors (added at Mahrukh's request, Maryam, 2026-12-03).
- Portfolio Constructor: `unresolved_sectors_resolved` lists what quant's
  tie-breaker resolved. It may contain `overall` when the overall stock view
  was tie-broken, alongside or instead of sector names.
- Quant selects individual stocks from the versioned PSX universe.
- Quant calculates all portfolio weights, PKR allocations and risk metrics.
- Quant applies single-stock, sector, equity and liquidity constraints.
- All source citations must refer to actual source records.
- All models reject undeclared fields.

## Validation rules

- Company price changes must identify their measurement period and observation date before the Sector Agent can use them.
- The initial Sector Agent supports explicitly dated one-day price changes only.
- Company fundamentals without verified point-in-time availability must not be used as historical evidence.
- Confidence scores range from 0 to 1.
- Percentages range from 0 to 100.
- MarketView must cover every sector in the active universe version.
- Portfolio weights must sum to exactly 100%.
- Portfolio weights use two decimal places.
- The rounding remainder is assigned to CASH.
- A portfolio must contain exactly one CASH allocation.
- Equity allocation must respect maximum equity.
- Cash allocation must respect minimum liquidity.
- Each individual stock must respect maximum single-stock allocation.
- Each sector must respect maximum sector allocation.
- Rebalancing must respect must_keep holdings or explicitly report a constraint conflict.
- Every audit entry must have an actor attribution and valid source citation references.

## Schema version

Current proposed version: 2.0.

Changes to required fields or field meanings require team review.

## Run record and pipeline (proposed, Maryam, 2026-11-30)

`backend/app/orchestration/pipeline.py` runs one recommendation:
Risk Profiler, then Macro and Sector in parallel, then Debate, then the
Portfolio Constructor (which applies quant's tie-breaker to unresolved
sectors). It returns `RunResult` (`backend/app/schemas/run.py`), proposed as
the shared format of a finished run for the API and the frontend:

- `status`, `failed_step`, `error`; a failed step stops the run and later
  steps are `skipped`. Steps are never retried.
- `steps`: one `StepRecord` per step (status, start and finish times), also
  sent to an optional `on_event` callback for the live trace.
- `metadata`: `run_id`, times, `git_sha`, `universe_version` and
  `component_versions` (rules, prompt and model versions; Rule 4).
- `risk_profile`, `macro`, `sector`, `debate`, `portfolio`: each agent's
  output, `None` if the step did not run.

Isolation (Rule 1): the Macro and Sector input builders receive
`MarketAgentView`, which holds the date only. The pipeline never imports
the questionnaire: onboarding (`orchestration/investor.py`) seals the
answers into two zero-argument steps, `profile` and `build_context`.
`PortfolioBuildContext` (capital, holdings) goes only to the constructor
step for quant.
