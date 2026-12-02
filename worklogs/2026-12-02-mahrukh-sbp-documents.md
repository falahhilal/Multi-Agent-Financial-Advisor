# Session 2026-12-02 — SBP monetary policy statements and MPC minutes loader, first upload

**Who:** Mahrukh Shariq

## Decisions taken

All by Mahrukh:

- **SBP documents go to the private HF dataset**, team access only, not
  redistributed. Basis: the SBP terms review below found no restriction and
  no permission. Recorded in `docs/data-sources.md` (commit `15dd26c`).
- SBP terms review (2026-12-02): Privacy Statement, Disclaimer and site footer
  read. None addresses copying, storage, automated access or redistribution.
  The footer says "All Rights Reserved"; no separate licence found.
  `robots.txt` was blocked by SBP's firewall, so its content is unknown.
- Statements: `published_at` = decision date 23:59:59 PKT, stored in UTC and
  recorded as an inference (basis `"same_day_announcement_inferred"`).
  Minutes: `published_at` null (basis `"unknown"`).
- Effective dates are parsed from "with effect from", "effective from" and
  "w.e.f." in the statement text.
- pdfplumber `y_tolerance` set to 1.5 (default 3) to repair interleaved
  headings in the 2025-07-30 minutes.
- Page labels and footers are removed from chunks.
- Scope for this run: statements and minutes only. `MPS-Jan-2015-Eng.pdf`
  (33-page report) is deferred until there is a long-report path.

## Work done

All by Mahrukh:

- Loader `backend/jobs/macro_sbp_documents.py` and 58 tests in
  `backend/tests/jobs/test_macro_sbp_documents.py`. `ruff check` passes on
  both new files.
- Real run with upload on 2026-12-02: run ID `20261202T160847Z`, exit code 0,
  git commit `15dd26c`, `git_dirty` false.
- Upload to HF dataset `fyp-psx-advisor/fyp-data`, path
  `macro/sbp_documents/`:
  - data commit `4204a9db023e0cb60ccafdce0f511c0c35d88cfe`;
  - manifest copy commit `b4ed82fbc9fe0a26f18197c4f0d4b310876cd148`. This
    commit is not recorded inside the manifest, because the manifest is
    written before it is uploaded.
- HF repo confirmed private on the Hugging Face site on 2026-12-02.

Datasets touched:

- `macro_sbp_documents` (SBP monetary policy statements and MPC minutes)
  - Source: sbp.org.pk, PDFs downloaded by hand in a browser on 2026-11-30.
    Download log has 49 rows with source_url `https://www.sbp.org.pk`; the
    exact listing pages were not recorded. No per-file URLs exist, so
    `source_url_statements` and `source_url_minutes` are null in the
    manifest.
  - Run `20261202T160847Z`: 49 files -> 45 documents (25 statements,
    20 minutes). Four statements were saved under a second name (`Pr-`/`PR-`)
    and are counted once, with the alias kept. 688 chunks (199 mps,
    489 minutes). 25 decision rows.
  - Date range: 2015-03-21 to 2026-10-26.
  - Out of scope, counted and logged, not read: compendium 8, fsr 2,
    inflation_monitor 5, reports_mpr 3, slides 3 (21 PDFs).
  - Deferred: `MPS-Jan-2015-Eng.pdf` (33-page report, needs a long-report
    path).
  - Gaps: Dec 2025 decision (2025-12-15) has `rate_after` null by design,
    because the statement never states the new rate. Minutes have no
    publication date.
  - The loader logged exactly two warnings: the Dec 2025 `rate_after` flag
    and the Oct 2026 policy-rate date mismatch (see Problems found).

## Problems found

- **Policy-rate date mismatch for Oct 2026.** Of the 11 rate changes in the
  25 statements, 10 match the EasyData `macro_policy_rate` series date, which
  is the effective date. Only Oct 2026 differs: the statement says effective
  2026-10-27, the series has 2026-10-26. Cause unconfirmed.
- The `macro_policy_rate` series uses effective dates, with three exceptions:
  2020-04-16, 2020-05-16 and 2026-10-26.
- SBP's `robots.txt` could not be read (blocked by SBP's firewall).

## Still open

- **Before freeze:** a fresh `macro_policy_rate` run would show whether SBP
  corrected the Oct 2026 date (last fetch 2026-11-14).
- `MPS-Jan-2015-Eng.pdf` needs a long-report path.
- Out-of-scope folders (compendium, fsr, inflation_monitor, reports_mpr,
  slides) are not read.

## Next session should

1. Open the PR for `data/macro`.
2. Fresh `macro_policy_rate` run before freeze.
3. Then `quant/`, then RAG, grounding-lite and the Macro Agent.
