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

---

# Later on 2026-12-05 — saved run with all five agents; news workflow token

**Who:** Maryam Asif

Correction to the entry above: the run with all five agents was repeated
with its output saved, so figures are now reported (fourth run below).

## Work done

All by Maryam:

- **Fourth end-to-end run, output saved** (2024-06-03, `--per-sector 3`):
  run `8da846d3ad124cd9959442331b9778ae`, git `5e2aeb2`, all five steps
  succeeded in 4 min 40 s. Set up locally: a Python 3.12 environment from
  `backend/requirements.txt`; Mahrukh's macro files read from HF (nine
  indicator parquets and `macro/sbp_documents/processed/chunks.parquet`,
  read only); `macro_sbp` index built with `python -m jobs.rag_build
  --provider sentence` (688 chunks, 199 retrievable, as in Mahrukh's
  worklog). The `RunResult` JSON and log are kept outside git.
  - Macro hawkish (0.68), Sector and Macro both overall hold; they agreed
    on 2 of 7 propositions. 5 debated, 30 arguments, no violations, none
    resolved; the tie-breaker took the side with less in shares for all 5.
  - Portfolio: 18 stocks, 44.88% in shares, 55.12% cash, PKR 1,000,000.
  - Constructor explanation: 19 of 20 fields kept the model's text, so the
    PR #31 fix works on Groq.
- **Run backed up to HF**: the `RunResult` JSON and log are in the HF
  dataset as `pipeline_runs/run-20261205-8da846d3.json` and `.log`
  (commit `a99adae3`). `pipeline_runs/` is a new top-level folder for saved
  end-to-end runs, separate from `news/`; the files were first uploaded
  under `news/pipeline_runs/` and moved there.
- `docs/maryam-components.md` updated with the fourth run and findings 3
  and 4.
- **News workflow fixed**: the hourly RSS runs on Falah's repo failed at
  14:50 and 15:50 UTC with HF 401 Unauthorized, because the `HF_TOKEN`
  secret held an old token. Maryam updated the secret at 16:23 UTC; a
  manual run at 16:24 UTC succeeded (8/8 feeds, 240 items, 9 new) and
  uploaded to `news/rss/`. The feeds still held the items from the two
  failed hours, so no articles were lost.

### Datasets touched

| Dataset | Rows | Notes |
|---|---|---|
| `news_rss_articles` | 9 new | manual run after the token fix |
| `pipeline_runs/` (new folder) | 2 files | run 8da846d3 JSON and log |

## Problems found

- **The claim checker blocks some correct sentences.** Digits inside names
  count as numbers: "Broad money (M2) expanded 15.02417663 percent" was
  blocked for "2", and "the 10year Treasury yield 4.51 percent" for "10";
  the figures themselves were in the cited data. This follows the
  documented rule in `app/grounding/claim_extractor.py` (Mahrukh's code),
  so the matcher was not changed (Rule 2); the effect on the blocked-claim
  rate should be measured in the manual check.
- **Neither side changes its view in the debate.** As in the first run,
  no view changed in rounds 2 and 3, so the tie-breaker decided every
  disagreement.
- The news tags were read at HF `main`, not a pinned revision.

## Still open

- More saved runs per configuration (runs are not repeatable).
- Suggest to Mahrukh: count claim-checker false positives from digits in
  names (M2, 10-year) separately in the RQ1 manual check.

## Next session should

1. Repeat the run a few times with `--out` to measure how much it varies.
2. Suggest to Falah updating the ADR-0005 lines and asking the team to
   approve ADR-0006.
