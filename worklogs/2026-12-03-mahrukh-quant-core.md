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


