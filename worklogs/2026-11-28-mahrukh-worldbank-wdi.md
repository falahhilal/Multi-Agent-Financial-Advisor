# Session 2026-11-28 — World Bank WDI and Brent (Pink Sheet) loaders, first uploads

**Who:** Mahrukh Shariq
**Span:** 2026-11-28 to 2026-11-30

## Decisions taken

All by Mahrukh:

- (2026-11-30) **Brent is cleared for collection from the World Bank Pink
  Sheet** monthly workbook (`CMO-Historical-Data-Monthly.xlsx`), dataset
  `macro_brent`, HF `macro/brent/`. Basis: the World Bank commodity markets
  page links to the CC BY 4.0 section of the World Bank licence page. The
  workbook itself has no licence text, and its Description sheet (T8)
  credits Bloomberg Finance L.P., Energy Intelligence Group (EIG), OPEC and
  the World Bank for Brent. This is recorded as a limitation, not a full
  resolution of the vendor-data question. Reasoning is in the 2026-11-30 note
  in `docs/adr/0007-replace-fred-with-original-publishers.md` (ADR-0007 is
  still Proposed and the note is not yet reviewed by the team).
- (2026-11-28) WDI and Brent are separate datasets, each with its own loader
  and manifest: `macro_worldbank_wdi` (`backend/jobs/macro_worldbank_wdi.py`)
  and `macro_brent` (`backend/jobs/macro_brent.py`).
- (2026-11-30) Brent `published_at` = 10th of M+1 at
  23:59:59 Asia/Karachi, stored in UTC (basis `pinksheet_m_plus_1_day10`).
  For months first seen after the first run, it is the later of that date
  and the workbook's "Updated on" date + 1 day (basis
  `pinksheet_updated_on_plus_1d`). Details are in `docs/data-sources.md`,
  `macro_brent`.
- (2026-11-30) **TLS verification is never turned off.** If verification
  fails for `thedocs.worldbank.org`, the Brent loader stops with a message,
  and the workbook is downloaded manually and ingested with `--xlsx-file`,
  `--source-url` and `--downloaded-at`. These runs are marked
  `acquisition_method = manual_download`, with the file's SHA-256 and size.
- (2026-11-28) WDI `published_at` uses a conservative rule with no release
  evidence: 31 Dec of Y+1 for most series (basis `wdi_dec31_next_year`), and
  30 Jun of Y+2 for unemployment and the two external debt series (basis
  `wdi_jun30_year_plus_2`). For years first seen after the first run, it is
  the later of that date and the fetch date (basis
  `wdi_first_seen_fetch_date`). All are at 23:59:59 Asia/Karachi, stored in
  UTC.

## Work done

All by Mahrukh:

- (2026-11-28) Merged PR #17 (`data/macro` into `main`). Local `main` was
  fast-forwarded to `c16aa28`.
- (2026-11-28) Wrote `backend/jobs/macro_worldbank_wdi.py`, which covers 11
  annual WDI series for Pakistan from the World Bank Indicators API, and
  `backend/tests/jobs/test_macro_worldbank_wdi.py` (35 tests).
- (2026-11-30) Wrote `backend/jobs/macro_brent.py` and
  `backend/tests/jobs/test_macro_brent.py` (74 tests). The loader:
  - reads the workbook link from the commodity markets page and the xlsx with
    the standard library (zip size and path checks, no DTDs);
  - checks the reviewed header, unit and Description cells;
  - validates months, values and large moves;
  - lists revisions against the previous run.

  The full `tests/jobs` suite passed: 618 tests.
- (2026-11-30) Updated `docs/data-sources.md`: the World Bank section, the
  Pink Sheet terms, and a new `macro_brent` section with its checks, TLS
  fallback and known gaps. Updated `docs/plan.md` items 7 and 8 (Brent from
  the Pink Sheet, not EIA). Added the 2026-11-30 note to ADR-0007.
- (2026-11-30) Ran both loaders for real on committed code (`09e94a6`).
  `git_dirty` is false in both manifests, and both have 0 warnings.
  - `macro_worldbank_wdi`: run `20261130T001038Z`, uploaded to HF revision
    `c65aed3`.
  - `macro_brent`: run `20261130T001322Z`, uploaded to HF revision `c3c914e`.
  - Brent run `20261130T001255Z` was the `--no-upload` dry run (not
    uploaded); `20261130T001322Z` is the uploaded run that the manifest and
    HF revision `c3c914e` belong to.

  The manifest copies were uploaded in separate HF commits: `25c7649` for
  WDI and `5b5aa9f` for Brent. These two revisions are not recorded in the
  manifest files themselves.

## Datasets touched

| Dataset | Source | Date range | Rows | HF revision | Gaps |
|---|---|---|---|---|---|
| `macro_worldbank_wdi` | World Bank Indicators API, WDI (source 2), Pakistan, 11 annual series; WDI last updated 2026-11-11 | 1960–2025 | 626 | `c65aed3` (manifest copy `25c7649`) | see below |
| `macro_brent` | World Bank Pink Sheet monthly workbook, Brent only ($/bbl); workbook "Updated on" 2026-11-03 | 1960M01–2026M10 (802 months) | 802 | `c3c914e` (manifest copy `5b5aa9f`) | see below |

Gaps and limits (full lists in `docs/data-sources.md`):

- **Latest vintage only (both datasets).** WDI and the Pink Sheet revise
  history at each release. `published_at` bounds when a value first
  appeared, not when its revised value appeared. History before our first
  run is the vintage of that run.
- **WDI `published_at` has no release evidence.** The rule is conservative
  (see Decisions).
- **WDI unemployment** (`SL.UEM.TOTL.NE.ZS`) has no values for 2017 or
  2022–2024; only Labour Force Survey years exist.
- **WDI null years:** 100 years with a null value are kept in interim only.
  They fall before each series' start year (GDP growth from 1961, current
  account, reserves, remittances and debt service from 1976, FDI and
  external debt from 1970, unemployment from 1971) or in the unemployment
  gaps.
- **Brent:** no not-available months. The 10th-of-M+1 rule is inferred from
  observed release dates, not a published calendar. Third-party vendor
  credits (see Decisions).

## Problems found

- (2026-11-28, Mahrukh) Python's TLS verification failed for
  `thedocs.worldbank.org` on 2026-11-28 and succeeded on 2026-11-30; both
  uploaded runs fetched the page and workbook over verified TLS. The cause is
  unconfirmed. Verification was not turned off; the loader has the manual
  `--xlsx-file` fallback if it happens again.
- (2026-11-30, Mahrukh) The workbook's T8 credit repeats "Finance L.P."
  ("Bloomberg Finance L.P. Finance L.P."). The verbatim text is kept in the
  manifest, and the citation uses the cleaned text.

## Still open

- Tell the team that WDI and Brent are in. The data section of `CLAUDE.md`
  still names wbgapi and FRED.
- ADR-0007 and its 2026-11-30 Brent note still need agreement from Falah and
  Maryam.
- 216 existing ruff findings in older files under `backend/jobs` and
  `backend/tests/jobs` (not touched in this session).

## Next session should

1. Collect the SBP monetary policy PDFs (Mahrukh).
2. Test pdfplumber on them (Mahrukh).
3. Settle the policy-rate `published_at` rule (Mahrukh).
