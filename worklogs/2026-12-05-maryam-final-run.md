# Session 2026-12-05 — Groq fixes and the run with all five real agents

**Who:** Maryam Asif

Previous worklog: [2026-12-04-maryam-finbert-spotcheck.md](2026-12-04-maryam-finbert-spotcheck.md).

## Decisions taken

- (Maryam) The Constructor's `rationales` becomes a list of
  `{ticker, rationale}` items instead of a dictionary, because Groq's strict
  output format rejects the dictionary. A dictionary-shaped answer is still
  accepted and converted, so existing callers and test fakes keep working.
- (Maryam) Figures from today's run are not reported, because its output
  was not saved.

## Work done

- (Maryam) Ran the full pipeline for 2024-06-03 with all five real agents,
  after Mahrukh's Macro Agent and Portfolio Constructor were merged (PR #30).
- (Maryam) Fixed the two Groq problems the run showed (PR #31, merged):
  - `MacroAgent.from_groq_env` sets `reasoning_effort="low"`. Without it
    the Macro reply ran out of tokens before the required fields (Groq 400,
    "max completion tokens reached"). The setting was only in
    `scripts/run_macro_live.py`.
  - `ConstructorProse.rationales` is a list of `{ticker, rationale}`.
    Duplicate tickers count as a ticker-set mismatch. The prompt
    `portfolio_constructor_v1.md` describes the list.
- (Maryam) With both fixes the run with all five agents succeeded.
- (Mahrukh) Added tests for both fixes and named duplicate tickers in the
  rationale fallback text (PR #32, merged).
- (Maryam) Updated `docs/maryam-components.md`: sections 7 and 8 now cover
  all three end-to-end runs, the Groq fixes, and the current limitations.
- (Maryam) Brought the later 2026-12-04 worklog entry (reviews, fork
  workflows, run with the real Constructor) to `main`; it was only on the
  fork branch `maryam/demo-real-constructor`. That branch's demo change is
  not needed: Mahrukh's PR #30 wires the real Macro Agent and Constructor
  into the demo.

## Problems found

- The output of the run with all five agents was not saved, so there are
  no figures from it (allocation, debate outcome, claims blocked).
- Mahrukh's claim checker (`app/grounding`) is applied only to the Macro
  Agent; the Sector, Debate and Constructor text is not yet checked.
- The demo still gives the Sector Agent the company list only, no prices.

## Still open

- Repeat the run with `--out run.json` and keep the file (needs `HF_TOKEN`
  and `GROQ_API_KEY` in `backend/.env`). Several runs, since runs are not
  repeatable.
- Team approval of ADR-0006 and `RunResult` (ADR-0006 still says Proposed).
- The ADR-0005 lines in the two instruction files still say Proposed; it
  was withdrawn on 2026-11-30.

## Next session should

1. Repeat the five-agent run for 2024-06-03 with `--per-sector 3 --out`,
   and record the allocation, debate outcome and Macro grounding counts.
2. Suggest to Falah updating the ADR-0005 lines and asking the team to
   approve ADR-0006.
