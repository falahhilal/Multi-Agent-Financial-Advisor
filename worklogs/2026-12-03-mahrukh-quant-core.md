# Session 2026-12-03 — quant core

**Who:** Mahrukh Shariq
**Span:** 2026-12-03 to 2026-12-05

## Decisions taken

- (Mahrukh) Tie-break rule proposed by Mahrukh: the side whose stance puts less money in stocks wins. Sector ranks are underweight 0, neutral 1, overweight 2; overall ranks are reduce 0, hold 1, increase 2. Equal ranks raise `AllocationError`. Mahrukh implemented this in `quant/allocation.py` as `tie_break()` and tested it in `test_allocation.py`. Falah and Maryam agreed on WhatsApp; date not recorded. ADR-0006 is Falah's file and was not edited by Mahrukh.
- (Mahrukh) Mahrukh withdrew HHI, alphabetical fallback, and volatility tie-break ideas. The volatility option needs a portfolio-volatility function and a price-read path that do not exist yet; prices are unadjusted.

## Work done

- (Mahrukh) Implemented `app/quant`: universe, params, allocation, metrics, selection, board_lots, constraint_solver, and portfolio_output.
- (Mahrukh) Added `app/rag` macro_sbp collection: 688 chunks; embedding model all-MiniLM-L6-v2, dimension 384, provisional.
- (Mahrukh) Implemented `app/grounding` block and log_only modes.
- (Mahrukh) Implemented `app/agents/portfolio_constructor.py` and `app/agents/macro.py`, including the `digitless()` fix.
- (Mahrukh) Added `app/data/macro_indicators.py`, a new indicator loader. It loaded 176 indicators as of 2024-06-03, with 0 skipped. The demo uses 12 series: CPI YoY, CPI MoM, urban NFNE core, 3M T-bill cut-off, USD/PKR, total SBP reserves, M2 YoY, private credit YoY, Brent, EFFR, US 10Y, and broad dollar index.
- (Mahrukh) Updated `scripts/run_pipeline_demo.py`, replacing the Macro and Constructor placeholders with the real agents. `component_versions` now records `macro_v1`, `portfolio_constructor_v1`, the embedding provider, and config `pipeline_demo`.
- (Mahrukh) Changed `backend/app/schemas/portfolio.py` (Falah's schema; one-line change) so `unresolved_sectors_resolved` accepts `overall`; added tests and three lines to `docs/agent-contracts.md`.
- (Mahrukh) Set `MACRO_RETRIEVAL_K` to 3.
- (Mahrukh) Ran the offline tests `tests/scripts/test_run_pipeline_demo.py`, `tests/agents/test_macro_indicators.py`, `tests/agents/test_macro_agent.py`, `tests/grounding`, `tests/rag`, `tests/isolation`, and `tests/determinism`: 153 passed. After the k=3 change, the narrower run gave 43 passed.
- (Mahrukh) Created two pull requests into main: `feat/quant-core`, followed by `feat/constructor-rag` built on top of it. Both need one approving review; neither is merged.

## Problems found

- (Mahrukh) In the first live Groq run on 2026-12-05 using model `openai/gpt-oss-120b` on the free tier, preflight, the indicator loader, the 12 indicators, citations, retrieval, and the request reaching Groq worked.
- (Mahrukh) Run 1: Macro failed with 413 at the 8,000 tokens-per-minute limit after requesting 9,411 tokens at k=8. Mahrukh fixed this by setting k=3.
- (Mahrukh) Run 2: Macro failed with 400 because the reply was truncated before the JSON was complete. This was not fixed; the cause is not verified.
- (Mahrukh) The Constructor was skipped and has not run live.
- (Mahrukh) The macro_sbp RAG corpus contains 688 chunks: 199 retrievable and 489 `mpc_minutes` chunks with null `published_at`.
- (Mahrukh) Macro indicators: 176 loaded as of 2024-06-03, 0 skipped. Date range and row counts per indicator: not recorded.
- (Mahrukh) World Bank was skipped because the unit is null in all 626 rows.
- (Mahrukh) Policy rate was not used as an indicator because `published_at` is null in all 194 rows; it can only come from retrieved SBP text.
- (Mahrukh) Prices are unadjusted, rebalance cannot run in the pipeline, and the demo covers new-portfolio mode only.

## Still open

- (Mahrukh) Reviews and merge of both pull requests.
- (Mahrukh) Update the data sections of the two project instruction files after the pull requests merge.
- (Mahrukh) Fix the Macro token issue using `max_tokens` and/or reasoning effort.
- (Mahrukh) Run the Constructor live for the first time.

## Next session should

1. (Mahrukh) Obtain reviews and merge both pull requests.
2. (Mahrukh) Address the Macro token issue and run the Constructor live for the first time.
3. (Mahrukh) Update the data sections of the two project instruction files after the pull requests merge.


\## Added 2026-12-05

\### Decisions taken

\- (Mahrukh) Tie-break rule and ADR status unchanged.
\- (Mahrukh) Built rebalance mode in the Constructor; price lookup for the real-price check is kept in a separate script, and the pipeline demo is unchanged.
\- (Mahrukh) Kept \`portfolio_constructor_v1\` after the in-place prompt line change; the earlier entry records that the Constructor had not run live.

\### Work done

\- (Mahrukh) Falah merged PR #30 (\`feat/constructor-rag\`) into main.
\- (Mahrukh) Added the \`macro_v2\` prompt (copy numbers exactly, no digits in labels); v1 is kept. Any later ablation must use \`macro_v2\` throughout.
\- (Mahrukh) Added the Macro-only live script \`scripts/run_macro_live.py\` and its tests.
\- (Maryam) Groq fixes: \`reasoning_effort="low"\` for Macro, Constructor rationales as a list with an adapter for dict input, and the matching prompt line. Maryam reported a live run with all five agents working; Mahrukh has not verified it. \`reasoning_effort\` is not recorded in \`component_versions\`.
\- (Mahrukh) On top of Maryam's commit: duplicate tickers are now named in the rationale fallback warning; added tests for this, the list conversion and the Macro setting.
\- (Mahrukh) Wired rebalance mode into the Constructor using the solver in \`quant/constraint_solver.py\` (a93fd68). Actions and quantities come from code, rationales are fixed templates, and the model is not called. Solver notes, conflicts and target prices are recorded in the audit trail.
\- (Mahrukh) Added \`scripts/run_rebalance_check.py\` and its tests.
\- (Mahrukh) Ran it on real prices as of 2024-06-03 with synthetic holdings, constraints and debate: HBL (must_keep) held at 100, UBL reduced from 100 to 31, 16 new buys, cash 54.87%.
\- (Mahrukh) Last selected-suite run (agents, quant, scripts, grounding, rag, isolation, determinism): 424 passed, 8 failed; the failures are outside this work.
\- (Mahrukh) Opened pull requests #32 (Groq fixes, into main) and #33 (rebalance, into the #32 branch); neither is merged.

\### Datasets touched

\- (Mahrukh) Read only: company prices from HF \`fyp-psx-advisor/fyp-data\`, \`company/prices/normalized/\`, revision \`25df2b9edee6912823739a748f9e2f05e35bc9be\`; 18 ticker files, latest close on or before 2024-06-03 (all dated 2024-06-03). \`docs/data-sources.md\` records coverage 2015-01-01 to 2026-11-20 (SYS from 2015-02-06), 52,950 accepted rows and 62 rejected; rows were not recounted.

\### Problems found

\- (Mahrukh) Correction to the earlier "Run 2" entry: the 400 was the hidden reasoning budget cutting off the reply; low reasoning effort fixed it (strong evidence, small sample).
\- (Mahrukh) In about 5 Macro runs at k=3 and low effort, roughly half failed because a key finding omitted citation IDs of its passages. Grounding blocks in successful runs were checked as correct (rounded numbers, or digits in labels). \`macro_v2\` did not clearly beat v1.
\- (Mahrukh) Rebalance limits: the caller must supply current prices and a lookup; the pipeline demo does not run rebalance; prices are unadjusted; there is no limit on price age. Cash percentage includes rounding leftovers, so it differs slightly from cash amount over total.

\### Still open

\- (Mahrukh) One approving review for each pull request; #32 first.
\- (Mahrukh) Update the data sections of \`CLAUDE.md\` and \`AGENTS.md\`.
\- (Mahrukh) Citation repair in \`macro.py\`.
