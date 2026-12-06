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

---

# Continued on 2026-12-06 (same session) — three repeated runs

**Who:** Maryam Asif

## Work done

All by Maryam:

- Checked Falah's Sector Agent update before running (PR #35, commit
  `8d23736`: clearer citation rules; the overall view's citations are now
  checked against the supplied evidence). On `main` at `610aed0`, the
  agent, demo, orchestration, isolation, determinism, API, grounding, RAG
  and quant tests gave 451 passed.
- **Three more runs** for 2024-06-03 (`--per-sector 3`, same synthetic
  investor), git `610aed0`: `c68d5314`, `ceb0ea31`, `5082c57f`. All
  succeeded (4 min 16 s to 5 min 6 s). Backed up to HF `pipeline_runs/`
  (commit `57c5ba7a`) with run `8da846d3`.
- `docs/maryam-components.md`: new "Repeated runs" section with a
  comparison table and findings 5 to 7.

### Datasets touched

| Dataset | Rows | Notes |
|---|---|---|
| `pipeline_runs/` | 6 files | three runs, JSON and log |

## Results

- The Sector view was the same in all four saved runs (before and after
  the prompt change). The Macro view changed for 2 or 3 sectors between
  runs, and its stance switched between hawkish and neutral.
- Shares 44.88% to 44.91%, cash 55.09% to 55.12%, 18 stocks every time;
  the sector split moved (Cement 9.00% to 12.93%).
- 18 propositions debated over four runs, 3 resolved, all by Macro moving
  to the Sector view.
- 14 Macro claims blocked over four runs: 8 for digits in names, 4 for
  rounded figures, 1 correct figure with the wrong citation, 1 unsupported
  attribution to SBP's monetary policy committee.

## Problems found

- Run 8da846d3 used the Sector prompt before PR #35, so it is not the same
  code version as the three new runs.
- The claim checker treats a rounded figure (15.0% for 15.02417663%) as a
  different number; together with digits in names, 12 of the 14 blocks
  were not hallucinations.

## Still open

- More dates and investor profiles before reporting run-to-run variation.
- Suggest to Mahrukh: classify blocked claims (digits in names, rounding,
  wrong citation, unsupported) in the RQ1 manual check.

---

# Continued on 2026-12-06 (same session) — SDS diagrams and blocked-claim check

**Who:** Maryam Asif

## Decisions taken

- (Maryam; agreed by the team, including Mahrukh as owner of
  `app/grounding`) A claim-checker fix was agreed: digits inside names (M2,
  10-year, 3-month) are not numbers, and a figure written with decimals also
  matches a more precise cited figure that rounds to it. It is kept on a
  local branch and **not merged**: with it, test runs failed at the debate
  because the debate request exceeded Groq's free-tier limit of 8,000 tokens
  per minute. No results from those runs are reported.
- (Maryam) A second fix, letting each debate side see and cite the other
  side's evidence from round 2, is kept as a proposal and not applied: it
  has never run on the real model and changes the ADR-0006 debate.

## Work done

- (Maryam) SDS diagrams under `docs/sds/`: 30 diagrams (HTML with SVG) and 11
  screenshots of the running frontend, exported to SVG, PNG and PDF, with
  Word-ready SVG and JPG copies in `docs/sds/exports/for-sds-doc/`, an index
  (`diagram-index.md`) and an architecture analysis. The backend is drawn
  from `main` (`084f077`). The frontend's API connection is drawn from
  Falah's branch `feature/frontend-integration` (`646287c`), not yet merged;
  the affected figures say so.
- (Maryam) Redrew all 30 SDS diagrams in plain UML / draw.io style (Arial,
  white background, standard draw.io fills, lowercase stereotypes, no
  all-caps labels). Content unchanged; all exports regenerated. Colour
  kept, but coloured arrows are also drawn bold so every diagram still
  reads correctly when printed in black and white.
- (Maryam) Reflowed all 30 SDS diagrams so they print legibly in the SDS:
  each canvas is sized to its content, the smallest text is 12 px, and
  every figure now prints at 7.5 to 9.6 pt (before: about 5 pt). Standard
  UML notation throughout: component and database shapes, stick-figure
  actor, crow's-foot ERDs with PK/FK columns, black arrows, no legends.
  ERD entities, fields and relationships are unchanged. Captions now name
  the branch without status remarks, and use "sample data" for pages that
  show fixed content.
- (Maryam) `.gitignore`: ignore `.omc/`.
- (Maryam) Checked each of the 14 claims blocked in the four saved runs
  against the passage it cited. **Correction to the 2026-12-06 results
  above:** the claim "SBP's monetary policy committee notes moderate pickup
  in activity ..." is supported by its cited passage (SBP monetary policy
  statement, 18 March 2024: "The MPC noted ... moderate pick-up in economic
  activity ..."). It was blocked only because the passage says "MPC", not
  "SBP" or "Monetary Policy Committee". So 13 of the 14 blocks were checker
  false positives and 1 was a real error (a correct USD/PKR rate cited to
  the dollar index), not 2. At least 41 hard claims were checked: at most
  34% blocked, at most 2.4% real errors. `docs/maryam-components.md`
  finding 7 and the limitations were updated.

## Problems found

- The blocked-claim rate overstates errors about fourteen-fold on these
  runs (14 blocks, 1 real error). Causes: digits in names (8), rounded
  figures (4), a source named by acronym in the passage (1).
- Groq's free tier limits the pipeline: 8,000 tokens per minute per request
  and 200,000 tokens per day. Today's runs used up the daily limit.

## Still open

- The claim-checker fix needs Groq's paid tier, or a smaller debate input,
  before its runs can finish; then all configurations must be re-run.
- In the RQ1 manual check, label each blocked claim (digit in a name,
  rounding, source named differently, wrong citation, unsupported) and
  report the true-error rate alongside the blocked-claim rate.

## Next session should

1. Decide between Groq's paid tier and a smaller debate input, so the
   claim-checker fix can be run to completion.
2. Ask a second annotator to label the blocked claims, for the kappa the
   RQ1 protocol needs.
