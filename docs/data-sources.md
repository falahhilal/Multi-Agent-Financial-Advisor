# Data sources

One entry per dataset: purpose, format, consuming agent, where it lives, how
it is fetched, and the source's terms (checked **before** collecting; see
Rule 4 in `CLAUDE.md` and `AGENTS.md`). A dataset is not "collected" until it has
an entry here. Data lives in the private HF dataset `fyp-psx-advisor/fyp-data`
(`news/`, `company/`, `macro/`, one folder per stream); manifests are in
`backend/data_manifests/<stream>_<dataset>.json`.

Entries are grouped by stream. Each stream owner edits only their section.

---

## Company data stream (owner: Falah) — prices, actions and annual statements collected; Stream A incomplete

The canonical 18-ticker sector mapping is supplied in
`backend/universe/psx_v1.yaml`. Its deterministic CSV export is generated from
that file; sector names must not be inferred or replaced.

**Permission and current status.** The team confirms written permission for the intended PSX/pyPSX historical-price, corporate-action and company-fundamentals collection and sharing to its private Hugging Face dataset. This records only that permission as described by the team; it does not assert unrelated licensing or redistribution rights. On 2026-11-22, the 18 active-company price datasets, 386 corporate-action rows and 13,379 annual statement rows were published under `company/` in the existing private dataset. Prices remain partial after 62 of 53,012 source rows failed OHLC validation. Actions and fundamentals were successfully fetched from their SDK endpoints, but their source dates/fields do not support point-in-time use. Stream A remains incomplete.

**Historical prices — pyPSX 2.8.3 (pandas 2.3.3).** The provider’s [history archive documentation](https://docs.pypsx.com/pypsx-history-archive/) and [history API reference](https://docs.pypsx.com/api-history-archive/) describe the historical endpoint. The [fundamentals and dividends documentation](https://docs.pypsx.com/pypsx-fundamentals-dividends/) describes separate action/fundamentals APIs; their existence does not establish the PIT publication dates needed here. The installed package metadata identifies pyPSX as proprietary ([PyPI release](https://pypi.org/project/pypsx/2.8.3/)). The verified calls were `pypsx.get_archive_status()` and `pypsx.get_historical(ticker, start="2015-01-01", end="2026-11-20", adjust_splits=False, dividends=True)`. The earlier archive status reported daily prices from 1998-06-30 through 2026-11-20 and 1,517 symbols. On 2026-11-22 all 18 active tickers returned a nonempty response. The run contained 53,012 source rows, of which 52,950 passed normalized OHLCV validation; 62 rows across 16 tickers were rejected because open/close values were inconsistent with low/high. No ticker request failed. Accepted dates were 2015-01-01 through 2026-11-20 for 17 tickers; SYS began 2015-02-06. These are source results, not proof of complete sessions or overall data quality. One raw SDK snapshot and one normalized Parquet file were retained per ticker. The HBL sample fields were `symbol`, `datetime`, `open`, `high`, `low`, `close`, `volume`, `adj_factor`, `tr_close`, and `dividend`; the inspected sample had `adj_factor` 1.0 and null `tr_close`/`dividend`. The adapter requested as-traded prices (`adjust_splits=False`); it preserves the provider adjustment factor and dividend separately, leaves `adjusted_close` null, and does not synthesize total-return prices. The SDK emitted a pandas chained-assignment `FutureWarning` after successful calls; it is a compatibility warning, not a failed request.

**Corporate actions — pyPSX 2.8.3.** The installed SDK exposes `get_corporate_actions(symbol, start, end, include_quarantined=True)`. The 18-ticker 2015-01-01–2026-11-20 run returned 386 rows: 360 cash dividends, 2 bonus issues, 3 stock splits, 5 rights issues and 16 other events. These are endpoint results, not proof of event completeness. The inspected response includes ex-date and provider action/factor fields, but no announcement, publication or availability date. Quarantined/unapplied source events are retained. Ex-date is not treated as public availability; actions lacking availability dates are excluded from PIT access and adjustment validation remains unevaluated.

**Fundamentals — pyPSX 2.8.3.** `get_fundamentals(symbol, statement=None, wide=False)` returned 13,379 annual item rows for the 18 tickers, with observed year coverage from 2015 through 2025 or 2026 depending on ticker. The source identifies statement type, item, year and value. It does not supply publication/availability dates, unit or currency in the inspected response, and no quarterly period semantics were established. These records are archived and normalized for reference only; they are excluded from point-in-time reads and must not be backfilled into historical backtests. The endpoint’s returned row count does not establish complete historical statements or the requested derived metrics’ quality.

**Provider limits and open decisions.** pyPSX availability is not guaranteed. Its proprietary package metadata and the team’s permission statement do not establish unrelated licensing or redistribution rights. No approved PSX session calendar or ticker-specific suspension evidence is available in the current project. Adjusted-price validation, company-sector provenance and historical listing/delisting provenance remain unresolved. Do not infer missing sessions from weekdays. ENGRO remains historical metadata; no exact delisting date was invented. Board lots and listing dates remain null unless verified.

The price loader is `backend/jobs/company_ingest.py`; the auxiliary loader is `backend/jobs/company_aux_ingest.py`. Both are run from `backend/`, use per-ticker isolation and the shared HF helper under `company/`, and do not make pyPSX a runtime dependency. Raw SDK DataFrame snapshots preserve the returned table representation and attrs, not original HTTP wire bytes; normalized datasets are Parquet. The 2026-11-22 action upload has data revision `f36551e562b4c1db46553bc4d9b6ca96f67c23fd` and manifest revision `3f25136328dc3a0d3f595061a8613229cbb1c75d`; fundamentals revisions are `ae5d72543dbfbcef7f4adbd4bf81bb26eb921929` and `64ea2cddd199496f7d0de61aecf7f2133b91b8f9`. All 58 files in each dataset folder, including the manifest, were remotely checked for size; content checksums were verified. Canonical manifests are `backend/data_manifests/company_company_actions.json` and `backend/data_manifests/company_company_fundamentals.json`. Price upload details remain in `backend/jobs/company_data.md`.


---

## News & text stream (owner: Maryam)

### news_rss_articles

| | |
|---|---|
| Purpose | Point-in-time news text for the Sector Analyst (FinBERT sentiment, retrieval) and the Macro Agent (policy/macro coverage, mostly Dawn). Builds the archive the backtests need, since free news APIs keep only ~1 month. |
| Loader | `backend/jobs/news_rss.py`, feeds in `backend/jobs/config/news_feeds.yaml`; hourly via `.github/workflows/news_rss_hourly.yml` |
| Fetch mode | `append_only_snapshot`: RSS cannot be re-fetched historically; the HF copy is the archive of record |
| Location | HF `news/rss/`: `raw/fetch_date=D/<run>_<feed>.xml.gz` (unmodified feed responses), `articles/fetch_date=D/part-<run>.parquet` (new articles only), `index/article_ids.parquet` (dedupe index), `runs/fetch_date=D/run-<run>.json` (per-run log), `manifest.json` |
| Format | Parquet, one row per article: `article_id` (sha256 of canonical URL, 16 hex), `url`, `canonical_url`, `source`, `feed_name`, `feed_url`, `feed_role`, `guid`, `title`, `published_at` (UTC), `published_at_raw`, `published_tz` (original offset), `fetched_at` (UTC), `summary`, `full_text` (plain text from `content:encoded`), `full_text_source`, `language`, `categories`, `author`, `tickers_mentioned` (empty until tagging), `run_id` |
| Point-in-time key | `published_at`; `fetched_at` is the latest time the item could have been known to us |
| Coverage start | 2026-11-08. Earlier items exist only as far back as each feed still showed on that day |

Feeds (checked 2026-11-08):

| Feed | Role | Items | Window | Full text |
|---|---|---|---|---|
| brecorder.com/feeds/latest-news | primary | 30 | ~16 h (Sunday) | yes |
| tribune.com.pk/feed/business | primary | 25 | ~67 days | yes |
| dawn.com/feeds/business/ | primary | 30 | ~3 days | yes |
| brecorder.com/feeds/markets/stocks | filter (Pakistan/PSX terms) | 30, 3 kept | ~2 days | yes |
| thefinancialdaily.com/feed/ | test | 30 | ~6 days | no (summary) |
| pakistangulfeconomist.com/feed/ | test | 12 | weekly | no (summary) |
| propakistani.pk/feed/ | test | 10 | ~11 h | yes |
| nation.com.pk/rss/business (added 2026-11-20) | primary | 100 | ~6.5 days | no: fetched from each article page (`fetch_pages`) |

Not used: brecorder `feeds/pakistan/markets` and `feeds/business-finance/pakistan`
(reported stale), Profit / Pakistan Today (reported dead).

**Terms and access** (read 2026-11-08; robots.txt allows our User-Agent on all
seven feed URLs; no site's terms mention RSS, bots or automated access):

- **Business Recorder** (`/term-of-use/`): "You may not modify, copy,
  reproduce, republish, upload, post, transmit, or distribute, in any manner,
  the material…"; "You may print and download portions of material … solely
  for your own non-commercial use"; "Any commercial use … is strictly
  prohibited without express permission".
- **Dawn** (`/terms/`): "You shall not copy, reproduce, republish, …
  download, … or otherwise use the content of this website in any way except
  for your own personal, non-commercial use." Dawn's AI policy covers only
  Dawn's own use of AI.
- **The Express Tribune** (`/copyrights`): "Re-use of The Express Tribune
  content is NOT permitted without prior written consent"; "This material may
  not be published, broadcast, rewritten, redistributed or derived from."
  The RSS page offers feeds with "headlines, summaries and content".
- **The Financial Daily, Pakistan & Gulf Economist, ProPakistani**: no terms
  page found; only privacy policies.
- **The Nation** (`/copyrights`, read 2026-11-20): "Re-use, republication,
  distribution and modification of any content … for commercial purposes is
  strictly prohibited without written consent"; "Content can be
  used/consulted/printed for personal, academic or non-commercial purposes."
  robots.txt allows our User-Agent on feeds and article pages (disallows only
  admin and ajax paths). Its AI-use policy covers only The Nation's own
  newsroom use of AI.

Handling: the dataset is private, used only for non-commercial academic
research, and never redistributed; no article text is published in the thesis
or app beyond short quotations with citation. Per-feed `store_full_text: false`
switches a feed to headline, link and dates only (no summary, no raw snapshot)
if the team decides a source's terms require it.

**Decision (Maryam, 2026-11-08): keep full text for all seven feeds**, on the
basis above (private, non-commercial academic research, never redistributed).
The same applies to The Nation (added by Maryam, 2026-11-20), whose terms
explicitly allow academic, non-commercial use.
Supervisor confirmation still to be recorded. Removing text from HF later
means rewriting the dataset history, so revisit this early if it changes.

Known gaps and limits: items published and dropped from a feed between runs
are lost (BR and ProPakistani windows are ~11-16 h, so missing more than a few
hourly runs loses items); first sighting wins, so later edits are only in raw
snapshots; the BR stocks filter is a keyword match and can miss or wrongly
keep items; GitHub's cron can be delayed or skip runs at busy times.

### news_aaj_psx_archive

| | |
|---|---|
| Purpose | Historical PSX market news (2021 onward) for backtest windows the RSS archive cannot reach. Sector Analyst (FinBERT, retrieval). |
| Loader | `backend/jobs/news_aaj_psx.py` (run once; re-runs add only new articles) |
| Fetch mode | `reproducible`: the tag archive can be re-walked, though the site may edit or remove pages |
| Location | HF `news/backfill/aaj_psx/`: `articles.parquet`, `coverage_by_month.csv`, `raw/articles/<site_id>.html.gz`, `raw/listing/fetch_date=D/…`, `runs/` |
| Format | Parquet, one row per article: `article_id` (same scheme as news_rss), `site_article_id`, `url`, `canonical_url`, `source`, `title`, `published_at` (UTC, from the article page's JSON-LD), `published_at_raw`, `published_tz`, `modified_at`, `authors`, `summary`, `full_text`, `language`, `tags`, `tickers_mentioned` (empty), `listing_page`, `fetched_at`, `raw_file` |

First run 2026-11-08: 14 listing pages, **418 articles**, 0 errors, published
2021-01-14 to 2026-11-05. Per year: 2021: 9, 2022: 23, 2023: 82, 2024: 122,
2025: 125, 2026: 57. Median 3 articles a month; **11 of 71 months have none**
(2021-02, 05, 06, 07, 12; 2022-01, 10; 2023-02 to 05). This is what Aaj tagged
"pakistan-stock-exchange", not a complete record of PSX news. 56 articles are
syndicated from Business Recorder (author field).

**Terms and access** (read 2026-11-08): english.aaj.tv has no terms page; its
About page says it belongs to the Business Recorder Group, so Business
Recorder's terms are applied (see news_rss_articles). robots.txt allows
`/trends/` and `/news/` (disallows `/search`, print views, some author pages).
Requests at one per 3 s. Same full-text decision as news_rss_articles.

### news_gdelt_index

| | |
|---|---|
| Purpose | Index of historical PSX/KSE-100 articles (2017 onward) on Dawn, Tribune and Business Recorder: which articles existed and when GDELT saw them. Input to `news_gdelt_fulltext`, which fetches the article text. No article text here. |
| Loader | `backend/jobs/news_gdelt.py`; nightly at 21:41 UTC and on demand via `.github/workflows/news_gdelt_backfill.yml` |
| Fetch mode | `reproducible`: the API can be re-queried, but GDELT's index can change and it rate-limits heavily |
| Location | HF `news/backfill/gdelt/`: `articles.parquet`, `windows.parquet` (status of every 30-day query window), `coverage_by_month.csv`, `raw/` (API responses), `runs/`, `manifest.json` |
| Format | Parquet, one row per article: `article_id` (same scheme as news_rss), `url`, `canonical_url`, `title`, `seendate` (UTC; when GDELT saw it, **not** publish time), `domain`, `language`, `sourcecountry`, `socialimage`, `url_mobile`, `query_sha`, `window_start`, `first_fetched_at` |
| Query | `("KSE-100" OR "KSE100" OR "Pakistan Stock Exchange")` restricted to `brecorder.com`, `dawn.com`, `tribune.com.pk`; `mode=artlist`, 30-day windows from 2017-01-01 |

State on 2026-11-16: **8,946 articles**, seen 2017-01-01 to 2026-11-06;
119 of 121 windows complete (still failing on rate limits: 2017-06-30 to
07-30, and the current window). No window hit the 250-record cap.

| Year | Business Recorder | Dawn | Tribune |
|---|---|---|---|
| 2017 | 341 | 636 | 623 |
| 2018 | 0 | 591 | 545 |
| 2019 | 0 | 462 | 510 |
| 2020 | 4 | 440 | 411 |
| 2021 | 0 | 451 | 463 |
| 2022 | 0 | 461 | 304 |
| 2023 | 235 | 340 | 128 |
| 2024 | 398 | 270 | 258 |
| 2025 | 371 | 187 | 282 |
| 2026 | 0 | 30 | 205 |

Coverage limits, to be stated wherever this is used:

- **Business Recorder is missing from GDELT for 78 of 119 months**: nothing
  for 2018 to early 2023 (4 articles in 2020) and nothing after 2025-11. This
  is GDELT's coverage, not failed requests.
- Dawn has 9 months with no articles; Tribune has none.
- Coverage thins in 2026 (median 74 articles a month overall; 1 to 22 a month
  from 2026-02 on). The RSS archive is the main source from 2026-11-08.
- July 2017 is incomplete until its window succeeds.
- Only articles matching the three phrases are listed: this is not all PSX
  news, and "PSX" alone cannot be searched (GDELT rejects phrases under 4
  characters).
- GDELT counts a window's end date as a whole day, so items seen on a
  window's last day also come back in the next window (deduplicated).

**Terms and access** (read 2026-11-08, gdeltproject.org/about.html): "all
datasets released by the GDELT Project are available for unlimited and
unrestricted use for any academic, commercial, or governmental use of any
kind without fee"; redistribution allowed; "any use or redistribution of the
data must include a citation to the GDELT Project and a link to
https://www.gdeltproject.org/". The API asks for at most one request every
5 seconds; the job waits 10 s. Requests from shared IPs (cloud machines,
GitHub's runners) are often refused with 429, so the backfill took a week of
nightly retries.

### news_gdelt_fulltext

| | |
|---|---|
| Purpose | Article text for the links in `news_gdelt_index`: the historical (2017 onward) retrieval corpus for the Sector Analyst and the Macro Agent, covering the backtest windows the RSS archive cannot reach. |
| Loader | `backend/jobs/news_gdelt_text.py` (run on demand; re-runs fetch only links not yet settled and re-read stored pages for `no_text` rows) |
| Fetch mode | `reproducible`: pages can be fetched again, but publishers edit and remove them |
| Location | HF `news/backfill/gdelt_text/`: `articles.parquet`, `coverage_by_month.csv`, `raw/<domain>/<article_id>.html.gz` (unmodified pages), `runs/` |
| Format | Parquet, one row per GDELT link: `article_id` (same as `news_gdelt_index`), `domain`, `url`, `final_url`, `status`, `http_status`, `error`, `gdelt_title`, `title`, `seendate`, `published_at` (UTC, from the page), `published_at_raw`, `published_tz`, `modified_at`, `first_public_at`, `published_after_seen`, `authors`, `summary`, `full_text`, `language`, `tags`, `recovery_source` (`live`), `fetched_at`, `raw_file`, `attempts` |
| Point-in-time key | `first_public_at` = the earlier of the page's `published_at` and GDELT's `seendate` (Tribune stamps the last update as `datePublished`) |

Collected 2026-11-16 from the publishers' own sites (three runs, about
3.5 hours, one request every 3 s per site, 0 failed requests left).

| Status | Business Recorder | Dawn | Tribune | Total |
|---|---|---|---|---|
| ok (text recovered) | 1,266 | 3,823 | 3,692 | **8,781** |
| gone (404, or "page not found" / redirect to home page) | 5 | 2 | 21 | 28 |
| no_text (page loaded, text not parsed) | 0 | 0 | 5 | 5 |
| skipped (not an article: author, section, daily stock pages) | 78 | 43 | 11 | 132 |

8,781 of 8,814 article links (99.6%) have text. Text by year
(recovered / links): 2017 BR 259/264, Dawn 633/633, Tribune 619/621; no
later year misses more than 13 links on one site (Tribune 2018: 530/543). Median
73 articles a month across the three sites; 2026-10 and 2026-11 have fewer
than 10. `first_public_at` runs from 2016-01-11 (7 older articles GDELT saw
in 2017) to 2026-11-06. Median text length 2,100 to 3,400 characters by
site; the shortest is 316.

Known issues, to be handled by whoever reads this dataset:

- **Coverage is GDELT's**: no Business Recorder text for 78 of 119 months
  (2018 to early 2023, after 2025-11), because GDELT does not list them.
- **Duplicates**: 7 pairs of rows have identical text. Three are 2017 BR
  links with two slug variants of one article, one is a Dawn link that
  redirects to another (1333244 → 1333101), three are adjacent Dawn/Tribune
  ids the publisher posted twice. Deduplicate on `full_text` or `final_url`
  before indexing.
- Article ids for 2017 BR links come from the old `/YYYY/MM/DD/<id>` URL,
  so they do not match the `/news/<id>` ids the RSS archive uses. No
  overlap in dates, so nothing joins on them today.
- 372 Tribune rows (and 5 Dawn) have a page date later than GDELT's
  sighting; `published_after_seen` marks them and `first_public_at` uses
  the sighting.
- 48 Tribune rows have no `language` (page has no `lang` attribute); all
  are English.
- The 5 `no_text` rows are Tribune long-form pages with a different layout;
  the raw pages are kept. The 28 `gone` rows are candidates for the Wayback
  Machine, which this cloud machine cannot reach.

**Terms and access**: same sites and terms as `news_rss_articles` (Dawn,
Tribune, Business Recorder); robots.txt allows the article paths for our
User-Agent. Same full-text decision: private, non-commercial academic
research, never redistributed.

### news_nation_archive

| | |
|---|---|
| Purpose | Historical (2017 onward) market news from The Nation, for the Sector Analyst's and Macro Agent's retrieval corpus. Complements `news_gdelt_fulltext`, above all where GDELT lists no Business Recorder articles (2018 to early 2023). |
| Loader | `backend/jobs/news_nation_archive.py`, two resumable steps run on demand: `index` reads The Nation's daily sitemaps, `text` fetches the article pages picked from them |
| Fetch mode | `reproducible`: sitemaps and pages can be fetched again, but the publisher edits and removes pages |
| Location | HF `news/backfill/nation/`: `days.parquet`, `links.parquet`, `articles.parquet`, `coverage_by_month.csv`, `raw/sitemap_index/`, `raw/sitemaps/` and `raw/pages/<year>/` (unmodified responses), `runs/` |
| Format | `days.parquet`: one row per calendar day (`day`, `status`, `n_links`, `in_index`, ...). `links.parquet`: every article link in the sitemaps, all sections (`article_id`, `url`, `sitemap_day`, `url_day`, `slug`, `lastmod`). `articles.parquet`: one row per picked link: `article_id`, `url`, `final_url`, `url_day`, `slug_rule`, `status`, `http_status`, `error`, `title`, `published_at` (UTC, from the page), `published_at_raw`, `published_tz`, `modified_at`, `first_public_at`, `published_after_url_day`, `is_market`, `authors`, `summary`, `full_text`, `language`, `tags`, `fetched_at`, `raw_file`, `attempts` |
| Which links are fetched | URL slug contains a market word as a whole hyphen-separated word (`SLUG_RE`: psx, kse, stocks, shares, bourse, equities, bullish, bearish, index, points, investors, trading, market, ...); `slug_rule` = `slug-v1`. `is_market` = title or text names the PSX, the KSE indices, a stock exchange or the stock market. |
| Point-in-time key | `first_public_at` = the earlier of the page's `published_at` and the end (23:59:59 PKT) of the day in the URL |

Collected 2026-11-20 to 2026-11-21 (Maryam) from nation.com.pk, one request
every 3 s: the index in two runs (the second for the days the index left
out), the text in six (105-minute chunks; one
chunk was cut short by a machine restart and resumed from its checkpoint).
No request is left failed.

- **Days**: all 3,610 calendar days from 2017-01-01 to 2026-11-19 read.
  The sitemap index (`/sitemap.xml`) leaves out, in every month, the day
  whose number is the date it is read (the 20th of every month in the copy
  read on 2026-11-20, the 21st in the copy read on 2026-11-21), plus
  2022-02-17. Those daily sitemaps exist, so the job reads every calendar
  day; `in_index` only says whether the last copy of the index listed the
  day. 2022-02-17's sitemap is empty (0 links), the only day with none.
  Median 148 links a day.
- **Links**: 543,422 (all sections). 8,252 picked by the slug rule (1.5%).
- **Articles**: 8,250 `ok` with text, 2 `redirected` (below). 2,693 of
  the `ok` rows are `is_market` (about a third; the rest are slug matches
  such as "flour-market-prices" or "polio-drops-at-transit-points").

| Year | Links | Picked | ok | is_market |
|---|---|---|---|---|
| 2017 | 70,478 | 943 | 943 | 350 |
| 2018 | 66,152 | 900 | 900 | 324 |
| 2019 | 48,648 | 609 | 609 | 234 |
| 2020 | 50,002 | 791 | 791 | 192 |
| 2021 | 54,546 | 799 | 799 | 210 |
| 2022 | 53,474 | 893 | 893 | 287 |
| 2023 | 51,681 | 806 | 806 | 254 |
| 2024 | 54,277 | 813 | 813 | 277 |
| 2025 | 51,010 | 854 | 852 | 305 |
| 2026 (to 11-19) | 43,154 | 844 | 844 | 260 |

Every month from 2017-01 to 2026-11 has `is_market` articles: median 22 a
month, fewest 9 (2020-11), most 36 (2018-10). Median text length 1,632
characters (1,273 for `is_market` rows).

Known issues, to be handled by whoever reads this dataset:

- **The slug filter misses market stories whose URL has none of its
  words.** A sample of days found the daily market report was picked
  whenever one was filed, but this was not measured over the whole
  archive. `links.parquet` keeps every link, so a wider rule can be added
  later as `slug-v2` without reading the sitemaps again.
- **Redirects**: 2 links from 2025-01-28 (including
  `sbp-cuts-policy-rate-by-100-basis-points-to-12pc`) redirect to an
  unrelated story (`cold-forecast-for-lahore`). They are `redirected`, not
  `ok`; their stored text is the other story's. Use `status == "ok"`.
- **Duplicates**: 10 groups of `ok` rows (21 rows) share identical text:
  the same story under two slugs (one with a numeric suffix such as
  `-886763`), or posted again the next day (a 2022-11-23 PSX report also
  filed under 2022-11-24). Deduplicate on `full_text` and keep the earliest
  `first_public_at`.
- **Very short pages**: 36 `ok` rows have under 300 characters, 12 under
  100. Most are cartoon or photo pages whose only text is a caption
  ("STOCK MARKET"); 7 are `is_market`. Drop them before indexing.
- **Dates**: 11 rows carry a page date later than their URL day (updated
  pages); `published_after_url_day` marks them and `first_public_at` caps
  the date at the URL day. Use `first_public_at`, not `published_at`.
- The Nation's bylines are mostly wire and desk names (APP 1,605, Our Staff
  Reporter 1,325, NEWS WIRE 823, Agencies 744, Web Desk 606), so the same
  wire story may also appear in Dawn or Tribune rows of
  `news_gdelt_fulltext`.

**Terms and access**: The Nation's terms (`/copyrights`, read 2026-11-20)
allow use for "personal, academic or non-commercial purposes" (see the
RSS section above). robots.txt allows the sitemaps and article paths for
our User-Agent. The same full-text decision applies: private,
non-commercial academic research, never redistributed.

### news_finbert_sentiment (FinBERT kept; ADR-0005 withdrawn)

| | |
|---|---|
| Purpose | Article sentiment labels for the Sector Analyst, as in proposal FR-05. Read through `news_ticker_tags`, which joins them to company and sector tags. ADR-0005, which proposed dropping FinBERT, was withdrawn on 2026-11-30. |
| Loader | `backend/jobs/news_finbert.py` (run on demand: 2026-11-09, 2026-11-29; re-runs score only new rows) |
| Fetch mode | `reproducible`: derived from the news datasets with a pinned model |
| Location | HF `news/sentiment/finbert_0bc2ac10_t128/`: `scores.parquet`, `label_by_month.csv`, `runs/`. The `spotcheck_*.csv` files there are superseded by the sheet in `news_ticker_tags`. |
| Format | Parquet, one row per (`source_dataset`, `article_id`): `label`, `score_positive`, `score_negative`, `score_neutral`, `published_at`, `first_public_at` (point-in-time key), `input_kind`, `input_sha256`, `n_input_tokens`, `truncated`, `model_name`, `model_revision`, `max_tokens`, `scored_at`, `run_id` |

31,730 rows scored with `ProsusAI/finbert` at revision `0bc2ac10` (model
licence CC BY-NC-SA 4.0), title + start of body, 128 tokens (22,044 inputs
truncated). Rows whose source `status` is not `ok` are skipped (165 GDELT
full-text, 2 Nation).

| Source | negative | neutral | positive |
|---|---|---|---|
| news_rss_articles | 1,750 | 1,878 | 1,675 |
| news_aaj_psx_archive | 154 | 10 | 249 |
| news_gdelt_index (title only) | 3,193 | 2,843 | 2,947 |
| news_gdelt_fulltext | 4,320 | 1,144 | 3,317 |
| news_nation_archive | 3,023 | 2,378 | 2,849 |

**Hand check (2026-12-04, labelled by Maryam):** 60 market articles with
text, 20 per FinBERT label, labelled blind (`news_ticker_tags`,
`spotcheck_blind.csv`; labels in `spotcheck_labels.csv`). FinBERT agreed with the hand labels on 43 of 60 articles (71.7%, 95% CI
59% to 82%); Cohen's kappa 0.575 (moderate agreement beyond chance). By
label (FinBERT precision / recall against the hand labels): positive
0.85 / 0.74, negative 0.70 / 0.70, neutral 0.60 / 0.71. Main error: on
daily market reports FinBERT sometimes gets the direction wrong ("Stock
market gains 591.78 points" labelled negative; "Stocks lose 518 points"
labelled positive), and labels flat sessions negative with high confidence.
The sample has 20 articles per FinBERT label, so these figures describe
the three labels equally, not the archive's mix. One annotator only.
Other known symptoms: almost no
neutral labels for Aaj (2%); non-market stories are labelled too (filter on
`market_relevant`); the same article scored from its headline only (GDELT
index) and from its text (GDELT full text) can get different labels. Source
datasets were read only.

### news_ticker_tags

| | |
|---|---|
| Purpose | Which universe companies and sectors each news article mentions, whether it is about the stock market, and its FinBERT sentiment: the news input for the Sector Analyst (`NewsSentimentItem`). |
| Loader | `backend/jobs/news_tags.py` (run on demand after `news_finbert`); rules in `backend/jobs/config/news_tags.yaml` (`tags-v1`), checked against `backend/universe/psx_v1.yaml` |
| Fetch mode | `reproducible`: derived from the news datasets and FinBERT scores |
| Location | HF `news/tags/tags-v1/`: `tags.parquet`, `articles_by_ticker_year.csv`, `spotcheck_blind.csv`, `spotcheck_key.csv`, `spotcheck_labels.csv`, `runs/` |
| Format | Parquet, one row per (`source_dataset`, `article_id`): `url`, `title`, `first_public_at`, `input_kind`, `related_tickers`, `related_sectors`, `title_tickers`, `title_sectors`, `market_relevant`, `is_primary`, `sentiment_label`, `sentiment_score` (P(positive) - P(negative)), `finbert_run`, `tag_rules` |
| Point-in-time key | `first_public_at` (each source's own key; see the source entries) |

Run 2026-11-29 (Maryam): 31,735 rows; 22,946 distinct articles
(`is_primary`), of which 12,349 are market-relevant and 6,402 name a
universe company. Articles naming each sector (primary rows, 2016 to
2026-11-29): Cement 5,087, Commercial Banks 4,772, Oil & Gas Exploration
4,639, Fertilizer 4,029, Technology & Communication 2,967, Textile 2,256.
Every company has articles in most years (`articles_by_ticker_year.csv`);
the fewest are GATM (71), NETSOL (136), FATIMA (160) and NCL (179).

Known issues, to be handled by whoever reads this dataset:

- **A company tag usually means "mentioned", not "about".** Most tags come
  from daily market reports that list the day's movers. Only 342 articles
  name a universe company in the headline (`title_tickers`); those are
  about the company. Sentiment of a market report is the market's mood, not
  the company's.
- `market_relevant` fires on any mention of the PSX, the KSE or "stock
  exchange", so a few non-market stories pass (e.g. a security cordon near
  the exchange).
- Tags are keyword matches, not entity linking. Tested against known false
  friends (Habib Bank AG Zurich, Habib Metropolitan, Fauji Fertilizer Bin
  Qasim, "good luck"); ticker symbols count only in capitals and not in
  lines written mostly in capitals.
- ENGRO is tagged under Fertilizer as in the universe file
  (`historical_companies`; delisted January 2025).
- The hand spot-check sheet (`spotcheck_blind.csv`, 60 articles: 20 per
  FinBERT label, market-relevant, with text, shuffled, no FinBERT output)
  was labelled by Maryam on 2026-12-04 (`spotcheck_labels.csv`:
  `sample_id`, `article_id`, `human_label`, `finbert_label`,
  `finbert_prob`, `agree`, `labelled_by`, `labelled_on`; no article text);
  results in the `news_finbert_sentiment` entry.

### PSX Data Portal announcements and filings: not collected

Company announcements and filings (planned dataset `news_psx_announcements`)
are **not collected**. The team reports written permission for its intended
PSX/pyPSX historical-price collection and private HF dataset sharing; this
section does not treat that statement as permission for announcements,
filings, KSE-100 levels, unrelated endpoints, or other licensing and
redistribution rights. Verify the source-specific scope before collecting
those datasets. Announcements reported by the press are covered by the news
datasets above.

---

## SBP & macro stream (owner: Mahrukh)

### macro_policy_rate

| | |
|---|---|
| Purpose | SBP policy-rate history for the Macro Agent (monetary-stance signals) and the backtests (point-in-time rate regime; corridor context for `CASH` returns alongside T-bill yields). |
| Loader | `backend/jobs/macro_policy_rate.py`. Run manually after each MPC decision and before each experiment freeze (the series are As-Needed). Not scheduled in GitHub Actions, because the API key expires every 90 days. |
| Source | SBP EasyData API, dataset "Structure of Interest Rate: State Bank of Pakistan Policy Rates". Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`. The key is passed as `api_key`, read from `EASYDATA_API_KEY`, and never logged, stored or uploaded (the job scans every output for it). |
| Series | `TS_GP_IR_SIRPR_AH.SBPOL0030` State Bank of Pakistan's Policy (Target) Rate (role `policy_target`); `TS_GP_IR_SIRPR_AH.SBPOL0020` State Bank of Pakistan's Repo Rate (`repo_floor`); `TS_GP_IR_SIRPR_AH.SBPOL0010` State Bank of Pakistan's Reverse Repo Rate (`reverse_repo_ceiling`). Names are checked against `/meta` on every run; a mismatch aborts before any data is fetched. Each series' start date is read from `/meta`. |
| Fetch mode | `append_only_snapshot`. The API can be queried again, but SBP may revise or remove data without notice, so each run's raw responses are the record of what we saw. Changed, removed and back-filled observations against the previous run are logged as warnings. |
| Location | HF `macro/policy_rate/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (parsed, values as returned), `processed/policy_rate.parquet` (validated; rebuilt each run, HF history keeps earlier versions), `runs/fetch_date=D/run-<run>.json` (per-run log), `manifest.json` |
| Format | Parquet, long format, one row per series per observation: `series_key`, `series_name`, `series_role`, `observation_date`, `effective_to` (next observation of the same series, exclusive), `value` (percent), `unit`, `observation_status`, `status_comments`, `dataset_name`, `is_policy_rate`, `policy_rate_basis`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Policy-rate flag | The three series are never merged into one column. `is_policy_rate` is true when the value was the official policy rate for at least part of the time it was in effect: the O/N Reverse Repo from 2009-08-17 to 2015-05-24 (per the dataset description), the Policy (Target) Rate from 2015-05-25. The Reverse Repo series itself begins in 1956, but is flagged as the policy rate only from 2009-08-17 to 2015-05-24. The Repo Rate is never flagged. Policy rate on day d: take the series whose window contains d, then its latest row with `observation_date` ≤ d. |
| Point-in-time key | **None yet.** The API has no publication-date column. `published_at` is null with `published_at_basis = "unknown"`; `observation_date`, `fetched_at` and the portal last-refresh date (from `/meta`, when present) are stored instead. Decision (Mahrukh, 2026-11-12): option A now; announcement dates will come from a separate MPC calendar dataset (option E). |
| Coverage | Per-series start dates from `/meta` on 2026-11-12: Policy (Target) Rate 2015-05-25, Repo Rate 2009-08-17, Reverse Repo Rate 1956-01-01; last observation 2026-10-26; portal last refresh 2026-10-28. |
| Citation | State Bank of Pakistan, (2026), As-Needed data on <series name> from Structure of Interest Rate: State Bank of Pakistan Policy Rates, Source EasyData |

**Terms and access** (EasyData disclaimer read 2026-11-12):

- Data are provided for information and reference, with no warranty of
  accuracy or availability; SBP may alter data and methods without notice.
- Intended users include academia and researchers.
- The disclaimer does not address redistribution.
- Machine access is explicitly offered by the EasyData Developer Guide (REST
  API with a personal key; 2,000 requests/day, 250/hour; key valid 90 days).
  `easydata.sbp.org.pk/robots.txt` returned 404 (no restrictions) on 2026-11-12.
- The guide's sample code disables TLS verification (`verify=False`); our
  loader keeps default verification.
- The main site `sbp.org.pk` blocks automated requests and is **not** used as a
  source by any job.

Handling: private dataset, non-commercial academic use, never redistributed;
raw snapshots kept with `fetched_at`.

Known gaps and limits:

- **No publication date.** The API gives only the observation date, and it is
  not yet confirmed whether that is the announcement date or the effective
  date (SBP decisions usually take effect the day after announcement). Until
  the MPC announcement/effective-date calendar (follow-up dataset) exists, no
  backtest may read this series as point-in-time without a documented rule.
  See the date finding below: dates are mostly "with effect from", with three
  exceptions (2020-04-16, 2020-05-16, 2026-10-26).
- As-Needed frequency: a row exists only when a rate changes. Forward-fill to
  build a daily series; never back-fill before a series' first observation.
- No Target Rate before 2015-05-25, and no designated policy rate before
  2009-08-17, in this dataset.
- SBP may revise history silently; we only detect revisions between our own
  runs.
- Field names confirmed on 2026-11-12 (`/meta`: "Available Since", "Available
  Upto", "Last Refresh Date", "Reference Dataset Name"; `/data`: columns/rows
  layout from the Developer Guide).
- An expired key stops refreshes until it is renewed.
- Compared every row of all three series against SBP's OVR Repo History PDF
  (archive.sbp.org.pk copy, ends 2026-04-28) on 2026-11-12. All values match
  on every shared date. Differences: (a) EasyData's Reverse Repo lacks two
  1991 rows: 1991-02-26 (10%), which repeats the 1977-06-07 value and so
  carries no new information, and 1991-03-25 (12%), the only 1991 row that
  would change a value (EasyData goes from 10% on 1977-06-07 straight to 13%
  on 1991-10-10). Pre-2009 history is not used as the policy rate;
  (b) EasyData has two extra dates in all three series, 2020-04-16 and
  2020-05-16, each with the same values as the PDF rows for 2020-04-17 and
  2020-05-18; (c) EasyData also has 1956-1977 history and the 2026-10-26 row,
  which the PDF does not. Rows where only the Repo floor changed (e.g.
  2013-02-11) repeat the Reverse Repo value; this is genuine. Extra rows are
  kept as returned.
- The PDF labels its dates "with effect from", and EasyData's dates equal the
  PDF's except for the two extra 2020 dates, so `observation_date` is mostly
  the effective date but not consistently. There are three known exceptions:
  2020-04-16 and 2020-05-16 (the extra 2020 dates, which may be announcement
  dates), and 2026-10-26, where the Oct 2026 Monetary Policy Statement says
  "with effect from October 27, 2026" but EasyData dates the change
  (11.5 → 12) 2026-10-26. Checked against the 25 statements in
  `sbp_documents` (run 2026-11-30): 10 of the 11 rate changes they announce
  match the stated effective date; the Oct 2026 one does not. The cause of
  the Oct 2026 difference is unconfirmed. Do not treat `observation_date` as
  purely the effective or the announcement date.

### macro_tbill_auctions

| | |
|---|---|
| Purpose | Market T-bill yields so `CASH` earns a realistic return and the fixed-rule baseline is credible; short-rate context for the Macro Agent. |
| Loader | `backend/jobs/macro_tbill_auctions.py` (EasyData helpers shared with `macro_policy_rate` in `backend/jobs/easydata.py`). Run manually after auctions and before each experiment freeze. |
| Source | SBP EasyData API, dataset "Structure of Interest Rate: T-Bills Auction Result" (`TS_GP_BAM_SIRTBIL_AH`). Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`; key from `EASYDATA_API_KEY`, never logged, stored or uploaded (every output is scanned for it). |
| Series | `TS_GP_BAM_SIRTBIL_AH.TB0010` / `TB0020` / `TB0030`: Treasury Bills' Cut-off Yield 3-Months / 6-Months / 12-Months; `TB0040` / `TB0050` / `TB0060`: Treasury Bills' Weighted Average Yield 3-Months / 6-Months / 12-Months. Names are checked against `/meta` on every run after removing a leading ". " (the prefix appears only in the manual CSV's "Series Display Name"; the API names, in `/data` and `/meta`, have none; the strip rule stays); a mismatch aborts before any data is fetched. |
| Fetch mode | `append_only_snapshot`, with revision warnings between runs (same reasoning as `macro_policy_rate`). |
| Location | HF `macro/tbill_auctions/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (values and names as returned), `processed/tbill_auctions.parquet` (validated), `runs/fetch_date=D/run-<run>.json` (per-run log with check details and gap report), `manifest.json` |
| Format | Parquet, long format, one row per series per auction date: `series_key`, `series_name` (". " removed), `tenor_months` (3, 6, 12), `yield_type` (`cutoff`, `weighted_average`), `observation_date` (auction date), `value` (percent; null where SBP reports "Missing value"), `is_missing`, `unit`, `observation_status`, `status_comments`, `dataset_name`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = auction date 23:59:59 Asia/Karachi, stored in UTC; `published_at_basis = "auction_date_end_of_day_pkt"`. Evidence (Mahrukh, 2026-11-16): EasyData dates 30-Sep-2026 and 14-Oct-2026 are SBP auction dates (settlement is the next day); EasyData values match SBP's published cut-offs after rounding (11.9944 → 11.99, 11.9999 → 12); SBP results are public the same afternoon. **Checked on 2026 auctions only.** |
| Coverage | From the EasyData dataset web page on 2026-11-16: Available Since 24-Jun-2004, Available Upto 14-Oct-2026, Last Refresh Date 16-Oct-2026, frequency As-Needed. Manual CSV download (2026-11-14): 3,516 rows, 586 dates per series, no duplicates. |
| Citation | State Bank of Pakistan, (2026), As-Needed data on <series name> from Structure of Interest Rate: T-Bills Auction Result, Source EasyData |

**Terms and access:** as for `macro_policy_rate` (same EasyData disclaimer and
Developer Guide; `sbp.org.pk` is not used as a source). Same handling: private
dataset, non-commercial academic use, never redistributed; raw snapshots kept
with `fetched_at`.

Checks: the run **fails** on a wrong series key or name, duplicate dates,
unparseable dates, non-numeric values, values ≤ 0 or ≥ 100, dates after the
run date, fewer than two rows per series, or an empty value whose status is not
"Missing value". It **warns** on: first observation different from Available
Since, an unexpected dataset name, several units, yields outside [1, 35],
weighted average above cut-off by more than 0.01, cut-off/weighted-average
pairs with one side empty, a value present with status "Missing value", the
latest auction more than 45 days old, and revisions since the previous run.

Known gaps and limits:

- 507 rows (in the 2026-11-14 CSV) have status "Missing value", spread through
  2004-2024, mostly in the 6- and 12-month series. 503 of them are empty and
  are kept with `value` null and `is_missing` true; counts and dates are in
  each run log. The other 4 have a value (TB0030 and TB0060 on 2021-12-01 and
  2021-12-15); the value is kept (`is_missing` false) and the rows are listed
  in a warning.
- Some values lack a leading zero (e.g. ".1215"); they parse as numbers. TB0050
  on 2007-12-05 is .1215, which is implausible for a yield in percent and is
  flagged by the [1, 35] range warning, not corrected.
- Precision varies: most older values have up to 4 decimals; a few carry 7-9
  decimals (seen in both the 2026-11-14 CSV and the API; likely
  floating-point noise); 2026 values have 2 or fewer (SBP's published cut-offs
  are rounded, e.g. 11.9944 → 11.99). The run log records the maximum
  decimals per series.
- Expected warnings in the real data: weighted average above cut-off (e.g.
  6-month on 2009-10-07) and pairs with one side empty (e.g. 2024-10-02).
- Gaps of more than 21 days between auction dates (reported in `extra.gaps`,
  not warned): 2009-06-17 to 2009-07-15, 2010-06-16 to 2010-07-14, 2024-01-10
  to 2024-02-06, 2026-03-16 to 2026-04-15, 2026-09-02 to 2026-09-30.
- SBP held an auction on 2026-09-16 (settlement 2026-09-17) that is missing
  from EasyData.
- SBP also auctions 1-month bills; this dataset does not include them.
- The `published_at` rule was checked on 2026 auctions only. Older dates are
  assumed to be auction dates too, but this has not been verified.
- SBP may revise history silently; we only detect revisions between our own
  runs. An expired key stops refreshes until it is renewed.

### macro_inflation

| | |
|---|---|
| Purpose | Monthly inflation (headline CPI, core, WPI, SPI) for the Macro Agent's real-rate and price-pressure signals, and for real-return context in the backtest. |
| Loader | `backend/jobs/macro_inflation.py` (EasyData helpers in `backend/jobs/easydata.py`). Run manually after each monthly refresh (around the 5th) and before each experiment freeze. One run makes 120 requests (60 `/meta` + 60 `/data`; limits are 250/hour and 2,000/day per key): wait at least one hour between runs, and do not run other EasyData loaders in the same hour. |
| Source | SBP EasyData API, dataset "Inflation Snapshot (New Base: 2015-16)" (`TS_GP_PT_CPI_M`). Original data source: Pakistan Bureau of Statistics. Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`; key from `EASYDATA_API_KEY`, never logged, stored or uploaded (every output is scanned for it). |
| Series | 60 series, `TS_GP_PT_CPI_M.P00011516` to `P00601516`: 15 measures (National CPI, Urban CPI, Rural CPI, Urban Food CPI, Rural Food CPI, Urban Non-Food CPI, Rural Non-Food CPI, WPI, WPI Food, WPI Non-Food, SPI, Urban/Rural NFNE Core Inflation, Urban/Rural Trimmed Core Inflation) x 4 bases: Year-on-Year (`P0001`-`P0015`), 12-Months Moving average (`P0016`-`P0030`), Period average Since July (`P0031`-`P0045`), Month-on-Month (`P0046`-`P0060`). API names follow "<measure>; an Inflation Measure (<base> basis)", e.g. "National CPI; an Inflation Measure (Year-on-Year basis)"; the manual CSV's "Series name" column shows ", " instead of "; ". Confirmed 2026-11-21 for `/meta` (all 60 series passed the name check on the first `--no-upload` run) and for `/data` (the saved raw responses of that run). The loader expects the API's "; " form exactly. `index_group`, `region`, `component` and `measure_base` come from a fixed table in the loader, not from parsing names. Names are checked against `/meta` every run after removing leading dots and spaces (the manual CSV's "Series Display Name" indents with ". " or "............. "); a mismatch aborts before any data is fetched. |
| Fetch mode | `append_only_snapshot`, with warnings for value revisions and for status-only changes (status or status comment changed, value unchanged) between runs. |
| Location | HF `macro/inflation/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (values and names as returned), `processed/inflation.parquet` (validated), `runs/fetch_date=D/run-<run>.json` (per-run log with check details), `manifest.json` |
| Format | Parquet, long format, one row per series per month: `series_key`, `series_name` (leading dots and spaces removed), `index_group` (`cpi`, `core_nfne`, `core_trimmed`, `wpi`, `spi`), `region` (`national`, `urban`, `rural`; WPI and SPI are `national`), `component` (`general`, `food`, `non_food`; core and SPI are `general`), `measure_base` (`yoy`, `mma12`, `period_avg_since_july`, `mom`), `base_year` (`2015-16`), `observation_date` (month end), `value` (percent; null where empty), `is_missing`, `is_back_calculated` (`observation_date` before 2019-08-01), `unit`, `observation_status`, `status_comments`, `dataset_name`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = the 10th of the month after `observation_date`, 23:59:59 Asia/Karachi, stored in UTC, but never earlier than 2019-09-10 23:59:59 Asia/Karachi; `published_at_basis = "conservative_10th_next_month_rebase_2019_09"`. Evidence (Mahrukh, 2026-11-20): the SBP Advance Release Calendar 2026 (ARC.xls, archive.sbp.org.pk) lists the Inflation Monitor no later than the 3rd-6th of the following month, holidays moving to the next working day; EasyData updates key indicators the next working day after the PBS release and others after the Inflation Monitor; Oct-2026 data was refreshed 05-Nov-2026. The 2015-16 base was first published in September 2019 (August 2019 data); earlier months were back-calculated. National YoY 2019-07 = 8.38 and 2019-08 = 10.49 in the 2026-11-20 CSV match the figures reported at the September 2019 rebase. |
| Coverage | From the EasyData dataset web page on 2026-11-20: Jul-2016 to Oct-2026, monthly, Last Refresh Date 05-Nov-2026. Manual Long Format CSV (2026-11-20): 7,440 rows (60 series x 124 months), month-end dates 2016-07-31 to 2026-10-31, no duplicates, no skipped months. |
| Citation | State Bank of Pakistan, (2026), Monthly data from Inflation Snapshot (New Base: 2015-16), for 31-Jul-2016 to 31-Oct-2026, Source EasyData, Inflation Snapshot (New Base: 2015-16), 05-Nov-2026. Original data source: Pakistan Bureau of Statistics. (The loader writes the citation with the run's actual date range and refresh date to the run log and manifest.) |

**Terms and access:** as for `macro_policy_rate` (same EasyData disclaimer and
Developer Guide; `sbp.org.pk` is not used as a source). Same handling: private
dataset, non-commercial academic use, never redistributed; raw snapshots kept
with `fetched_at`.

Checks: the run **fails** on a wrong series key or name, duplicate dates,
unparseable or non-month-end dates, non-numeric values, values ≤ -100 or
≥ 1000, dates after the run date, fewer than two rows per series, or an empty
value whose status is not "Missing value". It **warns** on: an empty value
after a series' first value, leading empty values beyond the expected months,
a value present with status "Missing value", values outside [-50, 100],
skipped months, first observation different from Available Since, series
ending on different months, the latest month more than 45 days old, an
unexpected dataset name, several units, value revisions since the previous
run, and status-only changes since the previous run.

Known gaps and limits:

- Leading empty values are expected (status "Missing value"; the status
  comment explains the trimmed and 12MMA computation) and are kept with `value`
  null and `is_missing` true, without warning: every 12MMA series 2016-07 to
  2017-05; trimmed core YoY and period average 2016-07 to 2017-06; trimmed core
  12MMA 2016-07 to 2018-05; trimmed core MoM 2016-07. Counts are in each run
  log.
- 30 rows on 2026-04-30 (in the 2026-11-20 CSV) have status "Missing value"
  (comment "0") but a value; the value is kept (`is_missing` false) and the
  rows are listed in a warning. The other 30 April-2026 rows are "Normal" with
  comment "0". A later fix of these statuses is reported as a status-only
  change.
- Values range from about -7.4 (MoM) to 52.4 (Rural Food YoY, May 2023, a real
  value). Precision varies: most values have 1-2 decimals, about 540 have 7-9
  (e.g. 13.37790337); some lack a leading zero (".5", "-.3"). Values are stored
  as returned; the run log records the maximum decimals per series.
- Months before 2019-08 were back-calculated at the 2019 rebase, not published
  at the time (`is_back_calculated`); their `published_at` is floored at the
  rebase release.
- The `published_at` rule is conservative (10th of the next month) and was not
  checked month by month against actual release dates. A release delayed past
  the 10th would make the rule leak.
- Older bases (2007-08 and earlier) are not collected, so this dataset has no
  inflation before Jul-2016; backtest windows before then have no CPI series.
- EasyData `/data` returns invalid JSON for 21 series (seen 2026-11-21): the
  status comment on the leading empty rows, "The observation status is missing
  "MIS" due to trimmed inflation ...", has its quotes around `MIS` unescaped.
  Affected: trimmed core YoY (P0014, P0015), every 12MMA series (P0016-P0030),
  trimmed core period average (P0044, P0045) and trimmed core MoM (P0059,
  P0060). The manual CSV is not affected. The loader repairs only the exact
  bytes `missing "MIS" due` (escaping the quotes), only when the body does not
  parse, and only in memory for parsing; raw files keep the response exactly
  as returned. Repairs are counted per series in the run log (`json_repairs`);
  a repair on a series with no expected leading empties, or a count different
  from its leading empty rows, warns. Any other invalid JSON still fails the
  run.
- The loader requests 60 fixed keys and cannot detect series added to the
  dataset later.
- SBP may revise history silently; we only detect revisions between our own
  runs. An expired key stops refreshes until it is renewed.

### macro_fx

| | |
|---|---|
| Purpose | Daily PKR exchange rates for the Macro Agent's currency signals (PKR/USD above all) and FX context in the backtest. |
| Loader | `backend/jobs/macro_fx.py` (EasyData helpers in `backend/jobs/easydata.py`). Run manually after each monthly refresh (around the 5th) and before each experiment freeze. One run makes 46 requests (23 `/meta` + 23 `/data`); keep all EasyData runs within 250 requests per hour and 2,000 per day per key. The run log and the final log line give the row count per series. |
| Source | SBP EasyData API, dataset "Bank Floating Daily Average Exchange Rates (PKR per National Currency)" (`TS_GP_ES_FADERPKR_M`), source SBP. Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`; key from `EASYDATA_API_KEY`, never logged, stored or uploaded (every output is scanned for it). |
| Series | 23 series, `TS_GP_ES_FADERPKR_M.XRDAVG0010` to `XRDAVG0230`, unit PKR: "Daily Average Exchange rate of PAK Rupees per <currency>" for AUD, BHD, CAD, CNY, DKK, HKD, JPY, KWD, MYR, NZD, NOK, OMR, QAR, SGD, SEK, CHF, SAR, THB, TRY, AED, GBP, USD (`XRDAVG0220`), EUR (`XRDAVG0230`), in key order. Values are PAK Rupees per one unit of the currency (JPY per 1 yen: about 1.76 PKR in Oct-2026). `currency_code` and `currency_name` come from a fixed table in the loader, not from parsing names. Expected names are taken from the manual CSV's "Series name" column (2026-11-22) and are checked exactly against `/meta` on every run, after removing leading dots and spaces; a mismatch aborts before any data is fetched. Confirmed 2026-11-22: all 23 `/meta` names matched the CSV exactly on the first `--no-upload` run (including "Hong Kong Dollar" and "U.A.E. Dirham"). The spelling "Hon Kong" appears only on the EasyData dataset web page, not in the API or the CSV. |
| Fetch mode | `append_only_snapshot`, with warnings for value revisions and for status-only changes (status or status comment changed, value unchanged) between runs. |
| Location | HF `macro/fx/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (values and names as returned), `processed/fx.parquet` (validated), `runs/fetch_date=D/run-<run>.json` (per-run log with row counts and check details), `manifest.json` |
| Format | Parquet, long format, one row per series per date: `series_key`, `series_name` (leading dots and spaces removed), `currency_code` (ISO 4217), `currency_name`, `observation_date`, `value` (PKR per one unit of the currency), `unit`, `observation_status`, `status_comments`, `dataset_name`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = the 10th of the month after `observation_date`, 23:59:59 Asia/Karachi, stored in UTC; `published_at_basis = "monthly_release_10th_next_month"`. Evidence (Mahrukh, 2026-11-22): the dataset overview says "This daily data is compiled and disseminated on monthly basis"; Oct-2026 data was refreshed 05-Nov-2026; SBP publishes the same series as a monthly table ("Daily Average Banks' Floating Exchange Rates", BFER_Daily.pdf). **Consequence: backtests see each FX value up to about 40 days after its date** (a value for the 1st of a month becomes visible on the 10th of the next month). SBP's daily "Weighted Average Customer Exchange Rates" are a different series (buying and selling rates, close to but not equal to these values), public the same day, and are not collected. |
| Coverage | From the EasyData dataset web page on 2026-11-22: 02-Jul-2013 to 30-Oct-2026, daily, Last Refresh Date 05-Nov-2026. Manual Long Format CSV (2026-11-22): 75,325 rows (23 series x 3,275 dates), no empty values, all status "Normal", no duplicates. |
| Citation | State Bank of Pakistan, (2026), Daily data from Bank Floating Daily Average Exchange Rates (PKR per National Currency), for 02-Jul-2013 to 30-Oct-2026, Source EasyData, Bank Floating Daily Average Exchange Rates (PKR per National Currency), 05-Nov-2026. (The loader writes the citation with the run's actual date range to the run log and manifest; year and refresh date come from the Last Refresh Date, never the run date.) |

**Terms and access:** as for `macro_policy_rate` (same EasyData disclaimer and
Developer Guide; `sbp.org.pk` is not used as a source). Same handling: private
dataset, non-commercial academic use, never redistributed; raw snapshots kept
with `fetched_at`.

Checks: the run **fails** on a wrong series key or name, a `/data` response
that is not valid JSON (no repair, unlike `macro_inflation`), unparseable or
duplicate dates, dates after the run date, fewer than two rows per series, or
a value that is empty, non-numeric or ≤ 0. It **warns** on: weekend dates
other than the four known Saturdays, gaps of more than 14 days between
consecutive dates, a change of more than 10% against the series' previous
observation, series with different date sets or end dates, the latest date
more than 45 days old, first observation different from Available Since, an
unexpected dataset name, a unit other than PKR, a status other than "Normal",
value revisions since the previous run, and status-only changes since the
previous run. Status comments are kept as returned and never warned about.

Known gaps and limits:

- Dates are working days. Four Saturdays exist (2019-08-17, 2022-04-16,
  2022-04-23, 2022-04-30) and are allowed. Holiday gaps of up to 10 days
  (e.g. 2021-05-07 to 2021-05-17) are normal and not warned; the run log
  records the largest gap per series.
- Large real moves exist. USD +5.65% on 2023-01-26 and +6.35% on 2023-01-27
  (below 10%, no warning). Five moves above 10% against the previous
  observation (checked on all 23 series of the 2026-11-22 CSV) warn on every
  run, as expected: TRY (XRDAVG0190) −14.63% on 2018-08-13, −10.65% on
  2021-11-24, +28.10% on 2021-12-21; NOK (XRDAVG0110) −12.15% on 2020-03-19;
  CHF (XRDAVG0160) +13.84% on 2015-01-16. No other series has a move above
  10%.
- 29 rows have status "Normal" but an unrelated status comment ("Iraqi
  invasion of Kuwait from Aug-1990 till Sep-1991"): XRDAVG0030 2022-07-13 to
  2022-08-01 and XRDAVG0130 2016-12-05 to 2016-12-26. Kept as returned, not
  warned.
- Values carry 6-9 decimals (e.g. USD 2026-10-30 = 277.0589286) and are stored
  as returned; the run log records the maximum decimals per series.
- The `published_at` rule rests on the current monthly dissemination and one
  observed refresh date (05-Nov-2026). It was not checked against historical
  release dates; a release after the 10th would make the rule leak.
- No data before 02-Jul-2013; backtest windows before then have no FX series
  from this dataset.
- The loader requests 23 fixed keys and cannot detect series added to the
  dataset later.
- SBP may revise history silently; we only detect revisions between our own
  runs. An expired key stops refreshes until it is renewed.

### macro_reserves

| | |
|---|---|
| Purpose | Pakistan's gold and foreign exchange reserves (SBP, banks, totals) for the Macro Agent's external-position signals and reserve context in the backtest. |
| Loader | `backend/jobs/macro_reserves.py` (EasyData helpers in `backend/jobs/easydata.py`). Run manually each month after the Balance of Payments release (around the 20th-25th) and before each experiment freeze. One run makes 38 requests (19 `/meta` + 19 `/data`), about 2 minutes; keep all EasyData runs within 250 requests per hour and 2,000 per day per key. The run log and the final log line give the row count per series. |
| Source | SBP EasyData API, dataset "Gold and Foreign Exchange Reserves of Pakistan" (`TS_GP_EXT_PAKRES_M`), source SBP. Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`; key from `EASYDATA_API_KEY`, never logged, stored or uploaded (every output is scanned for it). |
| Series | 19 series, unit Million USD, `TS_GP_EXT_PAKRES_M.<code>`: Z00010 Gold reserves; Z00011 Special Drawing rights holdings; Z00012 Cash Foreign Currency with SBP-BSC; Z00013 Nostro balances of SBP; Z00014 Net Asian clearing unit balances; Z00015 IMF reserve position; Z00016 Cash reserve requirement and special cash reserve requirement (CRR/SCRR); Z00017 FE-25 deposits of banks; Z00018 Trade Nostro of banks; Z00019 Place abroad(other than FE-25) of banks; Z00020 Total SBP Reserves; Z00021 Trade Finance from FCA; Z00022 FE-25 Placements of banks in Pakistan; Z00023 FE-25 utilization-Others; Z00030 Net Reserves with SBP; Z00040 Total Banks Reserves; Z00050 Net Reserves With Banks; Z00060 Total Liquid FX Reserves; Z00070 Total Reserve Assets. `series_code` comes from a fixed table in the loader. Expected names are the manual CSV's "Series name" (2026-11-22) and are checked exactly against `/meta` on every run, after removing leading dots and spaces; a mismatch aborts before any data is fetched. Confirmed 2026-11-22: all 19 `/meta` names matched the CSV (after removing leading dots and spaces) on the `--no-upload` run and the uploaded run. |
| Fetch mode | `append_only_snapshot`, with warnings for value revisions and for status-only changes (status or status comment changed, value unchanged) between runs. |
| Location | HF `macro/reserves/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (values and names as returned), `processed/reserves.parquet` (validated), `runs/fetch_date=D/run-<run>.json` (per-run log with row counts, identity checks and check details), `manifest.json` |
| Format | Parquet, long format, one row per series per date: `series_key`, `series_name` (leading dots and spaces removed), `series_code`, `observation_date` (month end; 30 June before 1972), `value` (million USD), `unit`, `observation_status`, `status_comments`, `dataset_name`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = the 25th of the month after `observation_date`, 23:59:59 Asia/Karachi, stored in UTC; `published_at_basis = "bop_release_25th_next_month"`. Evidence (Mahrukh, 2026-11-22): SBP Advance Release Calendar 2026 (ARC.xls) releases liquid FX reserves weekly (Thursdays) and "Month end data is also released after dissemination of Balance of Payments"; Balance of Payments is released no later than the 16th-20th of the following month; Oct-2026 reserves were refreshed on EasyData 18-Nov-2026. **Consequence: backtests see each month-end value about 25 days after the month ends.** The weekly Thursday releases are not collected. The same rule is applied to the annual values before 1972. |
| Coverage | From the EasyData dataset web page on 2026-11-22: Jun-1948 to Oct-2026, monthly, Last Refresh Date 18-Nov-2026. Manual CSV (2026-11-22): 7,112 rows, no empty values, no duplicates, all status "Normal" (some status comments "." or "......."). One value per year (30 June) from 1948 to 1970, partial 1971, monthly from 1972. Spans per series (first - last): Z00010, Z00013, Z00020 1948-06 - 2026-10; Z00011, Z00018, Z00040 1971-06 - 2026-10; Z00012, Z00021, Z00022, Z00023 2005-07 - 2026-10; Z00014, Z00015 2020-06 - 2026-10; Z00016 1999-06 - 2005-06 (ended); Z00017 1998-07 - 2026-10; Z00019 2007-03 - 2026-10; Z00030, Z00050 2010-07 - 2026-10; Z00060 2010-07 - 2024-09 (ended); Z00070 1948-06 - 2024-09 (ended). |
| Citation | State Bank of Pakistan, (2026), Monthly data from Gold and Foreign Exchange Reserves of Pakistan, for 30-Jun-1948 to 31-Oct-2026, Source EasyData, Gold and Foreign Exchange Reserves of Pakistan, 18-Nov-2026. (The loader writes the citation with the run's actual date range to the run log and manifest; year and refresh date come from the Last Refresh Date, never the run date.) |

**Terms and access:** as for `macro_policy_rate` (same EasyData disclaimer and
Developer Guide; `sbp.org.pk` is not used as a source). Same handling: private
dataset, non-commercial academic use, never redistributed; raw snapshots kept
with `fetched_at`.

Checks: the run **fails** on a wrong series key or name, a `/data` response
that is not valid JSON (no repair), unparseable, duplicate or non-month-end
dates, dates after the run date, fewer than two rows per series, or a value
that is empty or non-numeric. Negative values never fail the run. It **warns**
on: a span different from the fixed table (first observation different from
the expected start; an ongoing series ending before the latest month; an ended
series ending earlier than expected or reappearing after its end), a skipped
month between two dates from 1972-01 on, a negative value in any series other
than Z00014, Z00018 and Z00040 (the row is kept), an identity mismatch above 1
million USD (below), the latest month more than 60 days old, first observation
different from Available Since, an unexpected dataset name, a unit other than
Million USD, a status other than "Normal", value revisions since the previous
run, and status-only changes since the previous run. Status comments are kept
as returned and never warned about.

Identities, checked on every month where the total and all its parts exist
(never used to fill values):

- Z00060 = Z00030 + Z00050 (manual CSV: 171 months, 0 mismatches);
- Z00070 = Z00010 + Z00020 + Z00040 (manual CSV: 640 months, 0 mismatches).

Known gaps and limits:

- **The two headline totals end at 2024-09.** Z00060 (Total Liquid FX
  Reserves) and Z00070 (Total Reserve Assets) have no rows after 2024-09-30,
  and the loader does not derive them. Consumers that need them later can
  rebuild them with the two identities above; the run log records how many
  months each identity checked.
- Annual values only (30 June) from 1948 to 1970, and a partial 1971; months
  are not checked for gaps before 1972. The step from the last 1971 value to
  1972-01 is also not checked, so a real gap at the end of 1971 would not be
  flagged.
- Negative values are real in Z00018 (Trade Nostro of banks, 224 months) and
  Z00040 (Total Banks Reserves, 10 months); Z00014 is a net balance and may be
  negative.
- Z00016 (CRR/SCRR) ended in 2005-06.
- The `published_at` rule rests on the 2026 Advance Release Calendar and one
  observed refresh date (18-Nov-2026). It was not checked against historical
  release dates; a historical Balance of Payments release after the 25th would
  make the rule leak.
- EasyData returns the latest revised values, not first-release vintages, so
  point-in-time use sees revised numbers.
- The loader requests 19 fixed keys and cannot detect series added to the
  dataset later.
- SBP may revise history silently; we only detect revisions between our own
  runs. An expired key stops refreshes until it is renewed.

### macro_money_supply

| | |
|---|---|
| Purpose | Weekly broad money (M2), its components, government borrowing and private-sector credit for the Macro Agent's liquidity and credit signals. |
| Loader | `backend/jobs/macro_money_supply.py` (EasyData helpers in `backend/jobs/easydata.py`). Run manually (weekly or monthly) and before each experiment freeze. One run makes 100 requests (50 `/meta` + 50 `/data`), about 5 minutes; keep all EasyData runs within 250 requests per hour and 2,000 per day per key (do not run it in the same hour as `macro_inflation`, which makes 120). The run log and the final log line give the row count per series. |
| Source | SBP EasyData API, dataset "Weekly Broad Money M2" (`TS_GP_BAM_M2_W`), source SBP. Endpoints `https://easydata.sbp.org.pk/api/v1/series/<series_key>/meta` and `/data`; key from `EASYDATA_API_KEY`, never logged, stored or uploaded (every output is scanned for it). |
| Series | 50 series, `TS_GP_BAM_M2_W.M000010` to `M000500` in steps of 10. Unit "Million PKR" for M000010-M000470, "Percent" for M000480-M000500 (YoY growth of private-sector credit, total deposits and M2). Main series: M000010 Currency in Circulation; M000030 Total Deposits with Scheduled Banks; M000070 Broad Money (liability side); M000080 Net Foreign Assets of the Banking System; M000110 Net Domestic Assets of the Banking System; M000140 Net Government Sector Borrowings; M000340 Credit to Private Sector; M000420 Broad Money (Assets  side); M000500 Memorandum: Broad Money (M2) - YoY growth. The full list of 50 names is the fixed table in the loader. Expected names are the manual CSV's "Series name" (2026-11-22), **including its double spaces** (M000420, M000430, M000440, M000450, M000460, M000470), and are checked exactly against `/meta` on every run after removing only leading dots and spaces; a mismatch aborts before any data is fetched. Corrected from the first `--no-upload` run (2026-11-22): M000020 is "Deposits with SBP excluding banks; IMF and other Intl. Organizations" in the API; the manual CSV export shows "," where the API returns ";" (as for CPI). The run aborted at the metadata check, before any data was fetched, and the expected name was changed to the API form. `series_code` comes from the fixed table. |
| Fetch mode | `append_only_snapshot`, with warnings for value revisions and for status-only changes (status or status comment changed, value unchanged) between runs. |
| Location | HF `macro/money_supply/`: `raw/fetch_date=D/<run>_<series_key>_{meta,data}.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (values and names as returned), `processed/money_supply.parquet` (validated), `runs/fetch_date=D/run-<run>.json` (per-run log with row counts, identity checks and check details), `manifest.json` |
| Format | Parquet, long format, one row per series per date: `series_key`, `series_name` (leading dots and spaces removed, double spaces kept), `series_code`, `observation_date` (Friday), `value` (million PKR, or percent for M000480-M000500), `unit`, `observation_status`, `status_comments`, `dataset_name`, `published_at`, `published_at_basis`, `portal_last_refresh_date`, `source_endpoint` (no key), `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = `observation_date` (the Friday) + 14 days, 23:59:59 Asia/Karachi, stored in UTC; `published_at_basis = "weekly_release_friday_plus_14d"`. Evidence (Mahrukh, 2026-11-22): SBP Advance Release Calendar 2026 releases weekly Broad Money (M2) no later than 10 days after the reporting period (as on the previous Friday), except revisions and public holidays; the 4 extra days are a margin for holidays. **Consequence: backtests see each weekly value 14 days after its Friday.** |
| Coverage | From the EasyData dataset web page: 04-Jul-2014 to 06-Nov-2026, weekly (Fridays). Manual CSV (2026-11-22): 32,250 rows (50 series x 645 Fridays), no empty values, no duplicates, all status "Normal", every gap exactly 7 days. Last Refresh Date 16-Nov-2026 (from `/meta` on 2026-11-22; the EasyData list had shown 11-Nov-2026 on 2026-11-20, before the data reached 06-Nov-2026). |
| Citation | State Bank of Pakistan, (2026), Weekly data from Weekly Broad Money M2, for 04-Jul-2014 to 06-Nov-2026, Source EasyData, Weekly Broad Money M2, 16-Nov-2026. (The loader writes the citation with the run's actual date range to the run log and manifest; year and refresh date come from the Last Refresh Date, never the run date.) |

**Terms and access:** as for `macro_policy_rate` (same EasyData disclaimer and
Developer Guide; `sbp.org.pk` is not used as a source). Same handling: private
dataset, non-commercial academic use, never redistributed; raw snapshots kept
with `fetched_at`.

Checks: the run **fails** on a wrong series key or name, a `/data` response
that is not valid JSON (no repair), unparseable or duplicate dates, dates
after the run date, fewer than two rows per series, or a value that is empty
or non-numeric. Negative values never fail the run (many series are negative
by construction). It **warns** on: a date that is not a Friday, a gap other
than 7 days between consecutive dates (a skipped week), series with different
date sets or end dates, an identity mismatch above 5 million PKR (below), the
latest date more than 30 days old, first observation different from Available
Since, an unexpected dataset name, a unit other than the series' expected unit,
a status other than "Normal", value revisions since the previous run, and
status-only changes since the previous run. Status comments are kept as
returned and never warned about.

Identities, checked on every Friday where the total and all its parts exist
(never used to fill values):

- M000070 = M000420, Broad Money liability side = assets side (manual CSV:
  one difference of 2.01 on 2020-02-21, rounding, below the tolerance);
- M000070 = M000010 + M000020 + M000030 (manual CSV: 0 mismatches).

Known gaps and limits:

- **Revised values only.** EasyData returns the latest revised values, not
  first-release vintages. M2 is revised (for example after SBP's annual
  accounts in October), so point-in-time use sees revised numbers, not what
  was public at the time. A thesis limitation.
- Revisions between our own runs are warned about with the full list of
  changed values (shared `diff_revisions` behaviour), so an annual revision
  can produce a very long warning in the run log and manifest.
- The `published_at` rule rests on the 2026 Advance Release Calendar. It was
  not checked against historical release dates; a holiday-delayed release
  more than 14 days after its Friday would make the rule leak.
- No data before 04-Jul-2014; backtest windows before then have no weekly M2
  from this dataset.
- The loader requests 50 fixed keys and cannot detect series added to the
  dataset later.
- An expired key stops refreshes until it is renewed.

### US series from their original publishers (not FRED)

FRED is not used: its terms forbid storing, caching or archiving its content
and using it to develop software, and every loader here stores snapshots on
HF (Proposed [ADR-0007](adr/0007-replace-fred-with-original-publishers.md)).
The three datasets below come from the institutions that produce the series.
They need no API key. Shared helpers are in `backend/jobs/us_macro.py`; the
generic file, revision and manifest helpers come from
`backend/jobs/easydata.py`. `macro_us_effr` and `macro_us_dollar_index` use
`common.http_get`; `macro_us_treasury_yields` uses `us_macro.get_bounded`,
which adds a total time limit per response (see that entry's known limits).

**`published_at` for US series.** US release date plus a fixed number of
days, at 23:59:59 Asia/Karachi, stored in UTC. US Eastern time is UTC−5
(EST) or UTC−4 (EDT); Pakistan time is UTC+5 with no daylight saving, so it
is 10 or 9 hours ahead. Every instant of US date D falls between D 09:00 PKT
and D+1 09:59:59 PKT, so D+1 23:59:59 PKT is after all of it whether or not
DST is in effect. No DST table is needed; the cost is up to about a day of
extra lag.

Expected constants (field names, feed title, element names, zip members,
series attributes) were fixed from manual downloads on 2026-11-23, kept in
`data/macro/manual/` (gitignored): `effr_last1.json`, `treasury_2026.xml`,
`FRB_h10_xml.zip`. Tests use synthetic fixtures with the same shape, not
these files.

### macro_us_effr

| | |
|---|---|
| Purpose | US policy-rate signal (effective federal funds rate) for the Macro Agent's external drivers. |
| Loader | `backend/jobs/macro_us_effr.py`. Run manually each week on Tuesday (Pakistan time) with the other US loaders, and before each experiment freeze. One run makes 2 requests (probe + full history), spaced by 2 seconds. No rate limit is documented; `markets.newyorkfed.org/robots.txt` returns 404 (no restrictions). |
| Source | New York Fed Markets Data API (no key). Probe `https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json`; history `https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate=1954-07-01&endDate=<today PKT>`. The early `startDate` asks for everything the API has; the API accepted it on the first run (2026-11-23). |
| Series | One series, EFFR, percent. Probe fields (manual download 2026-11-23): `effectiveDate`, `type` (`"EFFR"`), `percentRate`, `percentPercentile1/25/75/99`, `targetRateFrom`, `targetRateTo`, `volumeInBillions`, `revisionIndicator` (`""` when not revised); `footnoteId` appears on footnoted records. Field sets in the first full run (6,630 records): from 2016-03-01, percentiles and volume (2,694 records, one with `footnoteId`); 2008-12-16 to 2016-02-29, `intraDayLow`, `intraDayHigh`, `stdDeviation`, `targetRateFrom` and `targetRateTo` (1,810); before 2008-12-16, the same with `targetRateFrom` only, a single target (2,126). `targetRange` (API spec) did not occur but is accepted. The probe must have exactly one record of type EFFR with only the probe fields, or the run stops before the full request. |
| Fetch mode | `append_only_snapshot`. The NY Fed revises only on the same day (about 2:30 p.m. ET, if the change exceeds 1 bp) "except in extraordinary circumstances", but each run's raw responses are kept and revisions and revision-indicator or footnote changes against the previous run are warned. |
| Location | HF `macro/us_effr/`: `raw/fetch_date=D/<run>_effr_last1.json` and `<run>_effr_search.json` (unmodified), `interim/fetch_date=D/observations-<run>.parquet` (values as the JSON text, unknown fields in `extra_fields`), `processed/us_effr.parquet`, `runs/fetch_date=D/run-<run>.json`, `manifest.json` |
| Format | Parquet, one row per date: `series_key` (`EFFR`), `series_name`, `series_code`, `observation_date`, `value` (percent), `unit`, `percentile_1/25/75/99`, `target_rate_from`, `target_rate_to`, `volume_billions`, `target_range`, `intraday_low`, `intraday_high`, `std_deviation`, `observation_status` (= `revisionIndicator`, empty → null), `status_comments` (= `footnoteId`), `published_at`, `published_at_basis`, `source_endpoint`, `fetched_at`, `raw_file`, `run_id` |
| Point-in-time key | The NY Fed "publishes the EFFR for the prior business day … at approximately 9:00 a.m." (ET) and may revise it at about 2:30 p.m. ET the same day. Release date R = the next EFFR date in the series (EFFR dates are exactly the business days, so R is never earlier than the true release). `published_at` = R + 1 day, 23:59:59 PKT (`effr_next_business_day_plus_1d`); the +1 day covers the 2:30 p.m. revision, which is 00:30 PKT the next day in winter. The latest row has no next date and gets the fetch date at 23:59:59 PKT (`effr_latest_row_fetch_date`); it is recomputed on the next run. **Consequence: a Friday's EFFR is visible from Tuesday 23:59:59 PKT** (Monday release + 1 day). |
| Coverage | First `--no-upload` run (2026-11-23, run `20261123T100939Z`): 6,630 records, 2000-07-03 to 2026-11-19, business days only (holidays have no record), largest gap 4 days, no unknown fields; one weekend record (2003-07-20, below); records carry revision indicator `r` where the NY Fed revised them (listed in the run log). |
| Citation | Federal Reserve Bank of New York, Effective Federal Funds Rate (EFFR), daily, {first} to {last}, New York Fed Markets Data API (markets.newyorkfed.org), retrieved {date}. © {year} Federal Reserve Bank of New York. Content from the New York Fed subject to the Terms of Use at newyorkfed.org. (The loader writes it with the actual dates to the run log and manifest.) |

**Terms and access** (newyorkfed.org/privacy/termsofuse, last updated
9 June 2023; read 2026-11-23): "The New York Fed grants you a non-exclusive
license … to use, copy, and distribute Content for your personal or business
purposes" and you may "Download, store, and use Content in any format or
media". Automated access is allowed provided it does not disable, damage or
interfere with the website. Storing raw snapshots in the private HF dataset
and using them in our system is allowed. **Reference-rate notice:** wherever
the EFFR is shown to users, the terms require "The [DATA NAME] is subject to
the Terms of Use posted at newyorkfed.org" and a statement that the New York
Fed is not responsible for the republication and does not sanction or
endorse it. The loader stores this text in the manifest
(`extra.reference_rate_notice`): "The Effective Federal Funds Rate (EFFR) is
subject to the Terms of Use posted at newyorkfed.org. The New York Fed is not
responsible for publication of the EFFR by this project, does not sanction or
endorse any particular republication, and has no liability for your use."
"None of the Content is investment advice." The last part of the terms
(indemnification and similar) was only read as a summary.

Checks: the run **fails** on a probe that is not one EFFR record with known
fields, a record whose `type` is not EFFR, a missing date or rate, an
unparseable or duplicate date, a date after the run date, fewer than two
rows, or a non-numeric value in any numeric field. It **warns** on: weekend
dates not in the loader's reviewed `KNOWN_WEEKEND_DATES`, a gap of more than
4 calendar days, a rate below 0 or above 20, a daily change above 0.30 pp
from 2016-03-01 or above 1.00 pp before then on a day the FOMC target did not
change against the previous record (target = `targetRateFrom`,
`targetRateTo` and `targetRange` as returned; moves with a target change are
listed in the run log under `large_moves_with_target_change`, and moves in
the reviewed `KNOWN_MOVES` under `reviewed_large_moves`, not warned; moves
are checked within each period, not across 2016-03-01), a rate outside
the target range ± 0.10 pp from 2008-12-16, percentiles out of order, volume
≤ 0, unknown field names, a first date different from the expected start,
the latest date more than 7 days old, the probe disagreeing with the full
history, value revisions, and revision-indicator or footnote changes since
the previous run. Revised records are listed in the run log.

Known gaps and limits:

- The methodology changed on 2016-03-01 (volume-weighted median of FR 2420
  transactions, from a brokered-trade mean); the series is not one method
  throughout, and the record fields differ before and after.
- **2003-07-20 (a Sunday) has a record.** Its values (1.02, intraday low
  0.94 and high 1.13, standard deviation 0.02, target 1.00) are identical to
  Monday 2003-07-21's. Friday 2003-07-18 and Monday 2003-07-21 are both
  present and no date is duplicated (Saturday 2003-07-19 is absent, as
  usual). It looks like a misdated copy of the Monday record. Kept as
  returned; listed in `KNOWN_WEEKEND_DATES` so it does not warn again
  (reviewed by Mahrukh, 2026-11-23). Consumers that need one value per
  business day can drop it.
- **Large moves.** The first run had 15 moves above the thresholds. 10
  coincide with a target change and are not warned (2019-09-19, 2020-03-04,
  2020-03-16, the six 2022 hikes on 2022-05-05, 06-16, 07-28, 09-22, 11-03,
  12-15, and 2024-09-19). 5 have no target change and were reviewed as real
  (Mahrukh, 2026-11-23); they are in the loader's `KNOWN_MOVES` and listed in
  the run log under `reviewed_large_moves`, not warned: 2000-12-29 (−1.12 pp,
  year end), 2001-01-02 (+1.26), 2001-09-20 (+1.03, after 9/11), 2008-01-02
  (+1.05) and 2008-10-07 (+1.01), all from the brokered-trade period before
  2016. The first run had 72 target changes in total. Re-validating the
  first run's raw files offline with these lists gives 0 warnings.
- Thresholds are first guesses; the first run had no gap above 4 days, so
  `KNOWN_GAPS` is empty.
- Same-day revisions after our fetch are caught only by the next run.
- History before our first run is as the API serves it now; we cannot see
  past revisions.

### macro_us_treasury_yields

| | |
|---|---|
| Purpose | US long and short rates (10-year required; the full par curve gives slopes such as 10y−2y and 10y−3m) for the Macro Agent's external drivers. |
| Loader | `backend/jobs/macro_us_treasury_yields.py`. Run weekly on Tuesday (PKT) and before each experiment freeze. One request per year from 1990 to the current year (37 in 2026), spaced by 5 seconds, about 3-4 minutes, with an INFO line before and after each year (year, bytes, seconds, entries). The last complete year is fetched first as the probe (a change from the plan, which said the current year: the current year can be empty in early January). Requests go through `us_macro.get_bounded` (below): each year's whole response must arrive within 120 s, otherwise the connection is closed and the year is retried after 30 s, up to 3 attempts, then the run fails naming the year. Requests ask for gzip. No rate limit is documented; robots.txt is `User-agent: * / Allow: /`. |
| Source | US Treasury interest-rate XML feed (no key): `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value=YYYY`. |
| Series | 14 maturities, percent, element names from the 2026 feed: `BC_1MONTH`, `BC_1_5MONTH`, `BC_2MONTH`, `BC_3MONTH`, `BC_4MONTH`, `BC_6MONTH`, `BC_1YEAR`, `BC_2YEAR`, `BC_3YEAR`, `BC_5YEAR`, `BC_7YEAR`, `BC_10YEAR`, `BC_20YEAR`, `BC_30YEAR`. Expected starts (fixed table): 1-month 2001-07-31, 2-month 2018-10-16, 20-year 1993-10-01 and all others 1990-01-02 (from knowledge, to confirm on the first run); 4-month 2022-10-19 and 1.5-month 2025-02-18 (Treasury developer notice); 30-year not published 2002-02-18 to 2006-02-08 (Treasury: ceased 18 Feb 2002, resumed 9 Feb 2006). `BC_30YEARDISPLAY` (a display copy of the 30-year) and `Id` are kept in raw and interim only. Feed shape checked on the probe: title `DailyTreasuryYieldCurveRateData`; each entry has `m:properties` with `d:NEW_DATE` (`Edm.DateTime`, `YYYY-MM-DDT00:00:00`) and `d:BC_*` (`Edm.Double`); `d:BC_10YEAR` present. Unknown element names warn. |
| Fetch mode | `append_only_snapshot`: Treasury may correct values without notice; revisions against the previous run are warned. |
| Location | HF `macro/us_treasury_yields/`: `raw/fetch_date=D/<run>_par_yield_YYYY.xml` (one per year; the XML document as served, decompressed if the server sent gzip, otherwise unmodified; the run log records each year's content encoding, bytes and seconds), `interim/fetch_date=D/observations-<run>.parquet` (one row per entry per element, as returned), `processed/us_treasury_yields.parquet`, `runs/fetch_date=D/run-<run>.json`, `manifest.json` |
| Format | Parquet, long format, one row per maturity per date with a value: `series_key` and `series_code` (feed element), `series_name` ("Treasury par yield, 10 Yr"), `maturity_label`, `maturity_months`, `observation_date`, `value` (percent), `unit`, `published_at`, `published_at_basis`, `feed_updated` (the feed's `<updated>`), `source_endpoint` (the year's URL), `fetched_at`, `raw_file`, `run_id` |
| Point-in-time key | Treasury: par yields are based on quotes at about 3:30 p.m. and are "usually available" by 6:00 p.m. ET the same trading day, "but may be delayed". `published_at` = `observation_date` + 1 day, 23:59:59 PKT (`treasury_same_day_plus_1d`); 6:00 p.m. ET is 03:00 or 04:00 PKT the next day, and the rule also covers a delay until about 2 p.m. ET the next day. |
| Coverage | 2026 feed (manual download 2026-11-23): 223 dates, 2026-01-02 to 2026-11-20, all 16 elements on every date, longest gap 4 days (holiday weekends); Good Friday 2026-04-03 is present. First full `--no-upload` run (2026-11-23, run `20261123T124214Z`): all 37 years 1990-2026, 100,160 rows, about 18 s per year, no stall; no first-date or gap warnings, so the expected start dates in the fixed table are confirmed. |
| Citation | U.S. Department of the Treasury, Daily Treasury Par Yield Curve Rates, {first} to {last}, home.treasury.gov interest rate XML feed (daily_treasury_yield_curve), retrieved {date}. (No citation is required; this is our wording.) |

**Terms and access** (read 2026-11-23): no copyright, reuse or citation
statement was found on home.treasury.gov (site policies and notices, privacy
policy, Interest Rate XML page, Treasury Open Data page). The only explicit
Treasury licence found is on fiscaldata.treasury.gov ("available to copy,
adapt, redistribute, or otherwise use for non-commercial and commercial
purposes"), which covers Fiscal Data, not necessarily these pages. Use rests
on 17 U.S.C. §105 (no US copyright in works of the federal government); this
is a weaker basis than an explicit licence. robots.txt allows everything.
Storing raw snapshots privately and using them in our system is allowed on
that basis. Contact if certainty is needed: debt.management@treasury.gov.

Checks: the run **fails** on XML that does not parse or has a DTD, a wrong
feed title, an entry without `m:properties` or with other than one
`NEW_DATE`, a wrong `m:type`, an unparseable date, a date outside the
requested year, duplicate dates, dates after the run date, a non-numeric
value, a completed year with no dates, or a year where the 10-year is missing
on every date. A probe failure stops the run before any other request; a
shape failure in any year stops it before anything is written. It **warns**
on: unknown element names, weekend dates, a gap of more than 4 calendar days,
a completed year with fewer than 240 dates, a year with exactly 300 dates
(possible page cap), an empty current year, a maturity missing (no tag or
`m:null="true"`) on a date inside its span that is not in the reviewed
`KNOWN_MISSING_ALL`/`KNOWN_MISSING`, a value before its expected start
or inside the 30-year gap, a first value different from the expected start, a
value below −0.5 or above 20, a daily change above 1.00 pp (maturities up to
1 year) or 0.35 pp (2 years and longer) that is not in the reviewed
`KNOWN_MOVES` (moves are never measured across a series' publication gap:
the first value after the gap has no previous value), the latest date more
than 7 days old, and value revisions since the previous run. Reviewed
missing values and moves are listed in the run log per series
(`known_missing_in_span`, `reviewed_large_moves`).

Known gaps and limits:

- Methodology changed to the monotone convex method on 2021-12-06 (from a
  quasi-cubic Hermite spline).
- Maturities start at different dates and the 30-year has a four-year gap;
  curve measures must check which maturities exist on a date.
- Holidays and bond-market closures have no entry. The holiday calendar is
  the bond market's, not the federal one (Good Friday 2026 is present).
- **The first run stalled (2026-11-23).** The probe (2025, 249 entries)
  arrived; the next year's request then hung for over 10 minutes inside
  `r.read()` (chunked response, SSL read) with no retry warning, and was
  stopped by hand. Nothing was written. Reason: `common.http_get`'s
  `timeout` is the socket timeout, which bounds each connect and each read
  separately, not the whole response, so a body that keeps trickling bytes
  never times out. A silent server would have hit the 60 s socket timeout and
  logged a retry, which did not happen, so the response was most likely
  trickling: a CDN slowing a client it flagged after a burst of requests 2 s
  apart, or slow server-side streaming. Not confirmed. The browser opens
  the same URL quickly, but it sends a browser User-Agent and asks for gzip.
  Fix without editing `common.py`: `us_macro.get_bounded` keeps common's
  robots.txt check, User-Agent, per-host spacing and redirect policy (it
  uses common's private `_prepare`, `_wait_for_host` and `_opener`), reads
  with `read1()` and stops a response after a total of 120 s; it also asks
  for gzip (about ten times fewer bytes), and requests are now 5 s apart.
  If a year still fails after 3 attempts, the run stops naming it; do not
  work around it by changing the User-Agent. Raise it with the team instead.
  The cleaner long-term fix is a `total_timeout` parameter in
  `common.http_get`, to agree with Falah and Maryam.
- **Reviewed missing values** (first full run, Mahrukh, 2026-11-23;
  `KNOWN_MISSING_ALL` and `KNOWN_MISSING` in the loader, not warned again):
  2010-10-11 (Columbus Day 2010) is listed in the feed with no value for any
  maturity; the 3-month has no value on 2008-12-10, 2008-12-18 and
  2008-12-24 (bill yields not published during the crisis). Consumers must
  treat these as missing, not zero.
- **Reviewed large moves** (first full run, `KNOWN_MOVES`; 25 per-maturity
  moves on 11 dates, all real events): 1-month 2007-08-16, 2008-09-15,
  2023-05-04; 2-year 1994-04-04, 2001-09-13, 2008-09-15, 2008-09-19,
  2008-09-29, 2009-06-05, 2023-03-13; 3-year 1994-04-04, 2001-09-13,
  2008-09-15, 2008-09-19, 2008-09-29, 2022-06-13 (+0.35 pp, just above the
  threshold in floating point), 2023-03-13; 5-year 1994-04-04, 2001-09-13,
  2008-09-15, 2009-03-18; 7-year and 10-year 1994-04-04, 2009-03-18.
- **No move across a publication gap.** The first run warned on the 30-year
  2006-02-09 (−0.86 pp), an artifact: the first value after the 2002-2006
  gap was compared with the last value before it. Moves are now measured
  within each segment of a series. With these lists, re-validating the
  first run's raw files offline gives 0 warnings.
- `KNOWN_GAPS` is empty: the first run had no gap of more than 4 days.
- Corrections made after our fetch are caught only on the next run; earlier
  corrections are invisible.

### macro_us_dollar_index

| | |
|---|---|
| Purpose | Dollar strength for the Macro Agent's external drivers: the nominal broad dollar index, and the AFE and EME indexes (EME is the closest to PKR). |
| Loader | `backend/jobs/macro_us_dollar_index.py`. Run weekly on Tuesday (PKT), after the Monday release, and before each experiment freeze. One request per run. No rate limit is documented; `www.federalreserve.gov/robots.txt` returns 404 (no restrictions). |
| Source | Federal Reserve Board H.10 release XML (no key): `https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip`, confirmed by the manual download of 2026-11-23 from the "XML" link on the H.10 current release page. Not the Data Download Program (its preformatted packages end 2027-03-31) and not FRED. |
| Series | From `H10_data.xml` (SDMX-ML compact, 87 series in the 2026-11-23 file): `JRXWTFB_N.B` "Nominal Broad Dollar Index" (FX `BRD`), `JRXWTFN_N.B` "Nominal Advanced Foreign Economies Dollar Index" (`AFE`), `JRXWTFO_N.B` "Nominal Emerging Market Economies Dollar Index" (`EME`). Checked on every run before anything is written: zip has `H10_data.xml` (members other than `frb_common.xsd`, `H10_data.xml`, `H10_H10.xsd`, `H10_struct.xml` warn), message ID `H10`, each series exactly once with `CURRENCY="NA"`, `FREQ="9"` (daily), its `FX` code, `UNIT="Index:_1997_Jan_100"`, `UNIT_MULT="1"`, and the "Short Description" above. |
| Fetch mode | `append_only_snapshot`, required: the Board overwrites the zip at each release ("archived versions from previous dates will not be available"), and revises past index values when trade weights change. Revisions against the previous run are warned. |
| Location | HF `macro/us_dollar_index/`: `raw/fetch_date=D/<run>_FRB_h10_xml.zip` (unmodified, about 2 MB), `interim/fetch_date=D/observations-<run>.parquet` (the three series' observations as returned, `ND` rows included), `processed/us_dollar_index.parquet`, `runs/fetch_date=D/run-<run>.json` (ND dates, series attributes and annotations, release timestamp), `manifest.json` |
| Format | Parquet, long format, `A` rows only: `series_key` (`JRXWTFB_N.B` etc.), `series_name`, `series_code` (FX code), `observation_date`, `value`, `unit` (as returned), `unit_mult`, `observation_status`, `published_at`, `published_at_basis`, `release_prepared` (`message:Prepared`, as returned), `source_endpoint`, `fetched_at`, `raw_file`, `run_id` |
| Point-in-time key | H.10 country data "are updated weekly on Mondays at 4:15 p.m." (ET) with the previous week's daily values. `published_at` = the Monday after the observation's week + 2 days (Wednesday), 23:59:59 PKT (`h10_following_monday_plus_2d`). Monday 4:15 p.m. ET is 01:15 or 02:15 PKT on Tuesday; the extra day covers a release moved to Tuesday by a Monday holiday (to confirm). The loader warns if the release's `Prepared` date is later than the Tuesday after the latest week. **Consequence: a Monday's value is visible 9 days later, a Friday's 5 days later.** |
| Coverage | 2026-11-23 zip (prepared 2026-11-16T16:47:01): each series 5,445 dates, 2006-01-02 to 2026-11-13, every weekday present; 5,231 `A` and 214 `ND` (`OBS_VALUE="-9999"`, holidays); at most 15 `ND` days in a year; longest `ND` run 4 days (2010-02-08 to 02-11). Ranges: broad 85.47-130.04, AFE 81.38-124.85, EME 89.15-139.99; 4 decimals. |
| Citation | Board of Governors of the Federal Reserve System, H.10 Foreign Exchange Rates, Nominal Broad, Advanced Foreign Economies and Emerging Market Economies U.S. Dollar Indexes (JRXWTFB_N.B, JRXWTFN_N.B, JRXWTFO_N.B), daily, {first} to {last}, release prepared {prepared}, federalreserve.gov H.10 release XML, retrieved {date}. |

**Terms and access** (federalreserve.gov/disclaimer.htm, read 2026-11-23):
information on the Board's website "is in the public domain and may be copied
and distributed without permission" unless otherwise indicated; "Please cite
to the Board as the source of the information." Third-party copyrighted
material needs permission from its source; the H.10 pages note no such
restriction (the rates are noon buying rates in New York certified by the New
York Fed, a provenance note). Storing raw snapshots privately and using them
in our system is allowed.

Checks: the run **fails** on a response that is not a zip, a zip member name
with a path part, a missing or oversized (> 200 MB) `H10_data.xml`, XML with
a DTD or that does not parse, a message ID other than `H10`, a target series
missing or duplicated, a series attribute or "Short Description" mismatch, an
unparseable or duplicate date, a date after the run date, an `OBS_STATUS`
other than `A` or `ND`, a non-numeric `A` value, or fewer than two `A` rows.
Metadata failures stop the run before anything is written. It **warns** on:
extra or missing zip members, extra series attributes, a different "Long
Description", weekend dates, a weekday missing from the date grid, an `ND`
value other than `-9999`, more than 16 `ND` days in a year, a run of more than
4 `ND` days, a value outside 80-160, a daily move above 2% that is not in the
loader's `KNOWN_MOVES` list, a first date other than 2006-01-02, series with
different date sets, the latest value more than 14 days old, a release
prepared later than the Tuesday after the latest week, a missing `Prepared`
timestamp, and value revisions since the previous run.

Known moves above 2% in the 2026-11-23 file (listed in the loader and not
warned again): broad 2008-10-29, 2008-11-24, 2009-03-19, 2016-03-17; AFE
2008-10-29, 2008-11-24, 2008-12-08, 2008-12-11, 2008-12-17, 2008-12-19,
2009-01-21, 2009-03-19, 2011-09-22, 2016-03-17, 2016-12-15; EME 2008-10-06,
2008-10-08, 2008-10-09, 2008-10-14, 2016-11-09, 2020-03-12.

Known gaps and limits:

- **Indexation change on 2019-06-24.** The H.10 page says that effective
  2019-06-24 the Board changed the indexation of the daily broad, AFE and EME
  dollar indexes (see the H.10 Technical Q&As: before, the value on
  2006-01-02 was set to 100; after, the monthly average of January 2006 is
  100). Values before and after are not on the same indexation basis unless
  the Board's history has been restated; state this in the thesis.
- The unit code reads `Index:_1997_Jan_100` ("Index: 1997 Jan = 100" in
  `H10_struct.xml`), which does not match the January 2006 base in the
  Technical Q&As. Stored as returned.
- **Latest vintage only.** Past values are revised when trade weights change
  (about once a year; the Board's pages give 2025-03-24 and 2026-02-02 for
  recent weight changes). The zip has no archive, so history before our
  first run reflects the latest weights, not what was public at the time.
  Revisions after our first run are warned (and can be long, the open
  `diff_revisions` issue).
- No data before 2006-01-02 for these three series (the goods-only `V0.`
  versions start earlier but ended in 2019 and are not collected).
- The `published_at` rule assumes the weekly Monday release; it was not
  checked against historical release dates.

### World Bank (WDI and Pink Sheet)

Both come from the World Bank. WDI is collected (`macro_worldbank_wdi`);
Brent comes from the Pink Sheet monthly workbook (`macro_brent`, below;
decision by Mahrukh, 2026-11-30). Neither is fetched with `wbgapi`: the
loaders use plain HTTP through `common.http_get` so the raw responses are
stored unmodified, with the project's robots.txt check, User-Agent and
spacing (Mahrukh, 2026-11-28).

**Terms and access** (read 2026-11-28):

- WDI catalog entry
  (`datacatalog.worldbank.org/search/dataset/0037712/World-Development-Indicators`):
  "This dataset is licensed under Creative Commons Attribution 4.0".
- Public licences page (`datacatalog.worldbank.org/public-licenses`): CC-BY
  4.0 "allows users to copy, modify and distribute data in any format for
  any purpose, including commercial use"; "Users are only obligated to give
  appropriate credit (attribution)". The page adds mandatory terms for CC-BY
  datasets (non-binding mediation, then UNCITRAL arbitration).
- Every one of the 11 series' WDI metadata
  (`/v2/sources/2/series/<code>/metadata`) gives License_Type `CC BY-4.0`,
  including the IMF-sourced (CPI, reserves) and ILO-sourced (unemployment)
  series, so no third-party carve-out applies to them.
- World Bank Terms of Use, API section
  (`worldbank.org/en/about/legal/terms-of-use-for-datasets`): "You may not
  use the APIs in a manner that exceeds reasonable request volume", and
  "You agree not to facilitate access to Materials by using our APIs
  without entering into binding agreements with users". No numeric rate
  limit is published. Our HF dataset is private and team-only, so we do not
  give others access through the API.
- ML or research use is not mentioned; CC BY 4.0 covers "any purpose".
  No official WDI citation format was found; the loader's citation names
  the World Bank, WDI, the retrieval date and CC BY 4.0.
- Pink Sheet (Brent): the commodity markets page
  (`worldbank.org/en/research/commodity-markets`) links to the CC BY
  section of the public licences page; that is the licence basis recorded
  for `macro_brent`. The workbook itself has no licence text (the workbook
  updated 2026-11-03 was searched: no licence, terms or copyright wording
  in any sheet or document property). For Brent it credits Bloomberg Finance L.P., Energy
  Intelligence Group (EIG), OPEC and the World Bank (`Description!T8`); the
  loader's citation names all four. Decision to collect on this basis:
  Mahrukh, 2026-11-30 (ADR-0007 note).
- robots.txt on 2026-11-28: `api.worldbank.org/robots.txt` and
  `thedocs.worldbank.org/robots.txt` return 404 (no restrictions; also how
  `common._robots_for` treats a 404); `www.worldbank.org/robots.txt` has
  `Allow: /` and disallows only search, apps, print and similar paths
  (`/en/research/` is allowed); `datacatalog.worldbank.org/robots.txt`
  lists only a sitemap.

Handling: private dataset, academic use, never redistributed; attribution
in the run log and manifest citation.

### macro_worldbank_wdi

| | |
|---|---|
| Purpose | Annual Pakistan macro indicators (growth, inflation history before 2016, external accounts, reserves cover, debt, unemployment) for the Macro Agent's structural context and the backtest. |
| Loader | `backend/jobs/macro_worldbank_wdi.py`. Run manually after a WDI release (see the WDI release notes; 2026 had releases in January, February, April, July, October and November) and before each experiment freeze. One run makes 23 requests, 2 s apart. No API key. |
| Source | World Bank Indicators API v2, World Development Indicators (source 2). Probe `https://api.worldbank.org/v2/sources/2?format=json` (WDI `lastupdated`); metadata `/v2/indicator/<code>?format=json`; data `/v2/country/PAK/indicator/<code>?source=2&format=json&per_page=1000` (no `date` parameter: every year the API has, 1960 on). |
| Series | 11, fixed table `SERIES` in the loader (table below). Names are checked exactly against `/v2/indicator/<code>` on every run; a mismatch aborts before any data request. |
| Fetch mode | `append_only_snapshot`. WDI can be queried again but returns only the latest vintage and revises history at each release, so each run's raw responses are the only vintages kept. |
| Location | HF `macro/worldbank_wdi/`: `raw/fetch_date=D/<run>_wdi_source_2.json`, `<run>_<code>_meta.json`, `<run>_<code>_data.json` (unmodified responses), `interim/fetch_date=D/observations-<run>.parquet` (all rows as returned, including years with a null value; values as JSON text), `processed/worldbank_wdi.parquet` (validated), `runs/fetch_date=D/run-<run>.json`, `manifest.json` |
| Format | Parquet, long format, one row per series per year with a value: `series_key` (WDI code), `series_name`, `country_iso3`, `observation_year`, `value`, `unit` (empty → null), `observation_status` (`obs_status`, empty → null), `decimal`, `is_fiscal_year`, `source_last_updated` (WDI `lastupdated`), `published_at`, `published_at_basis`, `published_at_rule`, `first_seen_at`, `first_seen_run_id`, `first_seen_after_initial_run`, `source_endpoint`, `fetched_at` (UTC), `raw_file`, `run_id` |
| Point-in-time key | `published_at` = the later of the rule date and, for (series, year) rows first seen after the dataset's first run, that run's fetch date (PKT); 23:59:59 Asia/Karachi, stored in UTC. Rule date for year Y: 31 Dec of Y+1 (basis `wdi_dec31_next_year`); 30 Jun of Y+2 for DT.DOD.DECT.GN.ZS, DT.TDS.DECT.EX.ZS and SL.UEM.TOTL.NE.ZS (basis `wdi_jun30_year_plus_2`); first-seen date when later (basis `wdi_first_seen_fetch_date`). `first_seen_*` are carried over from the previous processed file, so a failure to read that file stops the run. Decision (Mahrukh, 2026-11-28). Evidence: on 2026-11-28 (WDI lastupdated 2026-11-11) every series already had 2025 values, so both rules are later than the observed availability for 2025. |
| Coverage | Manual download 2026-11-28 (WDI lastupdated 2026-11-11), table below. 626 rows with a value; 100 null years before series start dates or in gaps. |
| Citation | World Bank, World Development Indicators (WDI), Pakistan, 11 annual series, <first> to <last>; WDI last updated <lastupdated>; retrieved <date> from the World Bank Indicators API (api.worldbank.org/v2). External debt series (DT.DOD.DECT.GN.ZS, DT.TDS.DECT.EX.ZS) are produced by World Bank International Debt Statistics. Licence: CC BY 4.0. (Written by the loader to the run log and manifest.) |

| Code | Name (as returned by the API) | Source organisation (metadata, short) | Years with data (2026-11-28) | Rule | `is_fiscal_year` |
|---|---|---|---|---|---|
| NY.GDP.MKTP.KD.ZG | GDP growth (annual %) | national statistics, OECD, WB staff | 1961-2025 | Dec 31 Y+1 | true |
| FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | IMF International Financial Statistics | 1960-2025 | Dec 31 Y+1 | null |
| BN.CAB.XOKA.GD.ZS | Current account balance (% of GDP) | IMF Balance of Payments, WB, OECD | 1976-2025 | Dec 31 Y+1 | null |
| FI.RES.TOTL.MO | Total reserves in months of imports | IMF International Financial Statistics | 1976-2025 | Dec 31 Y+1 | null |
| NE.EXP.GNFS.ZS | Exports of goods and services (% of GDP) | national statistics, WB | 1960-2025 | Dec 31 Y+1 | true |
| NE.IMP.GNFS.ZS | Imports of goods and services (% of GDP) | national statistics, WB | 1960-2025 | Dec 31 Y+1 | true |
| BX.TRF.PWKR.DT.GD.ZS | Personal remittances, received (% of GDP) | WB staff, IMF Balance of Payments, OECD | 1976-2025 | Dec 31 Y+1 | null |
| BX.KLT.DINV.WD.GD.ZS | Foreign direct investment, net inflows (% of GDP) | IMF, WB International Debt Statistics, OECD | 1970-2025 | Dec 31 Y+1 | null |
| SL.UEM.TOTL.NE.ZS | Unemployment, total (% of total labor force) (national estimate) | ILO (Labour Force Surveys) | 1971-2025, none for 2017, 2022-2024 | Jun 30 Y+2 | null |
| DT.DOD.DECT.GN.ZS | External debt stocks (% of GNI) | WB International Debt Statistics | 1970-2025 | Jun 30 Y+2 | null |
| DT.TDS.DECT.EX.ZS | Total debt service (% of exports of goods, services and primary income) | WB International Debt Statistics | 1976-2025 | Jun 30 Y+2 | null |

Checks: the run **fails** on a probe that is not one source with id 2,
code WDI, name "World Development Indicators" and a `lastupdated` date; an
indicator whose id, name or source id differs (before any data request); a
response that is not the API's `[header, rows]` shape (API error messages
are quoted); more than one page; `total` different from the rows returned;
a header source id other than 2; a row for another indicator or country; a
year that is not four digits or is after the current year (PKT); a
duplicate year; a non-numeric value; fewer than two years with a value. It
**warns** on: unknown field names, a data page `lastupdated` different from
the probe's, a first year different from the fixed table, missing years
inside a series' span other than the reviewed gaps, the latest year more
than 2 years old, values outside each series' plausible range (fixed
table), a non-empty `unit` or `obs_status`, a non-integer `decimal`,
revisions since the previous run (one line per indicator: counts of
revised, removed, back-filled and status-changed years and the largest
change; the full list is in the run log; new years after the previous
latest year are listed in the run log only), values that moved while WDI
`lastupdated` did not change, and `lastupdated` going back.

Known gaps and limits:

- **Latest vintage only.** WDI revises history at each release; the
  `published_at` rule bounds when a year's value first appeared, not when
  its current, revised value appeared. History before our first run is
  the 2026-11-11 vintage. A thesis limitation.
- **Fiscal years.** WDI's country note for Pakistan: national accounts are
  fiscal-year based, fiscal year ending 30 June (year 2024 = FY2023/24).
  `is_fiscal_year` is true for GDP growth, exports and imports % of GDP.
  It is null, not false, for the other series because WDI does not state
  their period basis (the "% of GDP" ratios may divide calendar-year
  balance-of-payments flows by fiscal-year GDP).
- **CPI overlaps `macro_inflation`** from 2016 (annual average from IMF
  IFS, not PBS/SBP monthly). Its value here is the history before 2016,
  which `macro_inflation` does not have. `FI.RES.TOTL.MO` is a ratio
  including gold; `macro_reserves` has levels, so they do not duplicate.
- **Unemployment is sparse:** the national estimate exists only for Labour
  Force Survey years (no 2017, 2022-2024). The modelled ILO series
  (SL.UEM.TOTL.ZS) is deliberately not used: its recent years are
  projections and the whole series is re-estimated each year.
- External debt series come from International Debt Statistics (IDS
  `lastupdated` 2026-11-05), served under WDI source 2.
- `--no-upload` runs read the previous processed file from local disk only;
  a local run after an uploaded run without the local file is treated as a
  first run (no first-seen bound).

### macro_brent

Brent comes from the World Bank Pink Sheet instead of EIA (ADR-0007),
because EIA republishes Refinitiv data. Brent only: the other oil columns
in the same sheet are not parsed. Decision to collect (Mahrukh,
2026-11-30): CC BY 4.0 per the commodity markets page, vendors credited in
the citation (see Terms and access above).

| | |
|---|---|
| Purpose | Monthly Brent crude oil price, an external driver for the Macro Agent (Pakistan is an oil importer) and the backtest. |
| Loader | `backend/jobs/macro_brent.py`. Run manually after each monthly Pink Sheet release (early in the month) and before each experiment freeze. Fetched mode makes 2 requests (page, workbook) plus robots.txt for each host, 2 s apart per host. No API key. Fallback: `python -m jobs.macro_brent --xlsx-file PATH --source-url URL --downloaded-at ISO8601 [--no-upload]` (no request; see TLS below). |
| Source | World Bank Commodity Price Data (The Pink Sheet), `CMO-Historical-Data-Monthly.xlsx`. URL discovery: the loader fetches `https://www.worldbank.org/en/research/commodity-markets`, collects every `<a href>`, and requires exactly one distinct URL whose path ends in `/CMO-Historical-Data-Monthly.xlsx`, https, host `thedocs.worldbank.org` (link text other than "Monthly prices" warns). The URL contains a hash that changes between releases, so it is never hard-coded. Manual mode checks `--source-url` the same way (https, host exactly `thedocs.worldbank.org`, no port, user or query, path ending in the workbook name). |
| Series | One: `pinksheet_crude_brent`, sheet `Monthly Prices` column C (C5 "Crude oil, Brent", C6 "($/bbl)", checked exactly on every run), periods in column A as `YYYYMmm` from row 7. `Description` row for Brent (found by its column B text "Crude oil, UK Brent…"; B8/T8 in the 2026-11-03 workbook) gives the series description and source credit. |
| Fetch mode | `append_only_snapshot`. The workbook is replaced at each release and holds the latest vintage only, so each run's raw workbook is the only vintage kept. |
| Location | HF `macro/brent/`: `raw/fetch_date=D/<run>_commodity-markets.html` (fetched mode: the page the link was taken from), `raw/fetch_date=D/<run>_CMO-Historical-Data-Monthly.xlsx` (the **whole workbook** exactly as received, every sheet and commodity, not only Brent), `interim/fetch_date=D/observations-<run>.parquet` (every data row as read: row, period text, cell, cell type, value text, formula flag), `processed/brent.parquet`, `runs/fetch_date=D/run-<run>.json`, `manifest.json` |
| Format | Parquet, one row per month with a value: `series_key`, `series_name` (C5), `unit` (`$/bbl`), `period` (`2026M10`), `observation_month` (first day), `value`, `published_at`, `published_at_basis`, `published_at_rule`, `first_seen_at`, `first_seen_run_id`, `first_seen_after_initial_run`, `first_seen_source_updated_on`, `source_updated_on` (A4 date), `source_url`, `source_sha256`, `source_cell`, `acquisition_method` (`fetched` or `manual_download`), `retrieved_at` (fetch time, or `--downloaded-at`; UTC), `raw_file`, `run_id`. Values are stored as read; float noise in the file (e.g. `106.40000000000001`) is not rounded. |
| Point-in-time key | `published_at` for month M = the 10th of M+1 at 23:59:59 Asia/Karachi, stored in UTC (basis `pinksheet_m_plus_1_day10`). For months first seen in a run after the dataset's first run: the later of that and the run's A4 "Updated on" date + 1 day at 23:59:59 PKT (basis `pinksheet_updated_on_plus_1d`); `first_seen_*` are carried over from the previous processed file, so a failure to read it stops the run. Evidence: the release dates seen (2025-03-04, 2025-12-02, 2026-05-04, 2026-11-03) are the second US business day of the month, never later than the 5th; each release's latest month is the month before. An inferred pattern from five dates, not a published calendar; an A4 date after the 10th warns. Decision (Mahrukh, 2026-11-30). |
| Coverage | Workbook updated 2026-11-03 (manual sample in `data/macro/manual/`, not uploaded): 802 months, 1960M01 to 2026M10, no blanks or not-available markers in column C; range 1.2 (1970M01) to 133.9 (2008M07). |
| Citation | The World Bank: World Bank Commodity Price Data (The Pink Sheet), monthly prices, "Crude oil, Brent" ($/bbl), <first> to <last>: Bloomberg Finance L.P.; Energy Intelligence Group (EIG); Organization of Petroleum Exporting Countries (OPEC); World Bank. Updated on <A4 date>; retrieved <date> from <xlsx URL> (linked as "Monthly prices" from https://www.worldbank.org/en/research/commodity-markets) — or "downloaded manually <date> from <xlsx URL>". Licence: CC BY 4.0. The repeated "Finance L.P." in T8 is cleaned in the citation; T8 is kept verbatim in the manifest as `extra.source_credit_verbatim` (B8 as `extra.series_description_verbatim`). |

Checks: the run **fails** (fetched mode, before anything is written) on a
page without exactly one workbook link, or a link that is not https on
`thedocs.worldbank.org`; on a TLS certificate verification failure (see
below); on a workbook over 25 MB. After the raw files are saved it
**fails** on: a file that is not a zip; a sheet or shared-strings target
with `..`, a leading `/` or a backslash; a missing part or sheet; a part
over 50 MB decompressed; any XML part with a DTD or entity declaration;
C5 other than "Crude oil, Brent" (if it moved, the message names the new
column; the loader never follows it) or C6 other than "($/bbl)"; an A4
that is not "Updated on <Month> <D>, <YYYY>" or is later than the
retrieval date + 1 day; a period that is not `YYYYMmm`; a duplicate or
missing month; a latest month at or after the A4 month; a blank, error or
text value in C other than the not-available markers `..` and `…`; a value
<= 0; fewer than 600 data rows; not exactly one `Description` row for
Brent. It **warns** on: not-available months (left out of processed and
listed); a first month other than 1960M01; a latest month earlier than the
month before A4; an A4 date more than 45 days before retrieval or after the
10th of the month after the latest month; values outside 1 to 200;
month-on-month log moves above 0.5 except the reviewed 1974M01 (+1.15) and
2020M03 (−0.51); changed `Monthly Prices` A1/A2 wording; `Monthly
Indices!A4` or the `Description` "Updated as of" date disagreeing with A4;
`Description` B/T text for Brent different from the reviewed text (the
attribution needs a re-check; a warning, not a failure); a formula in C
(the cached value is used); a Content-Type other than the xlsx type or a
final URL off `thedocs.worldbank.org` (fetched mode); revisions since the
previous run above 1e-6 (one line: revised, removed, became not available,
back-filled, with the largest change; the full list and new months are in
the run log); values that moved while the A4 date did not change; a
different workbook (SHA-256) with the same A4 date; and the A4 date going
back. An identical workbook is logged, and its snapshot still kept.

**TLS (verification stays on).** On 2026-11-28 Python failed with
"unable to get local issuer certificate" for `thedocs.worldbank.org`, while
curl with the Windows certificate store succeeded. A later check found
Python's default context verifying the same host successfully. The server
is behind Cloudflare; its leaf certificate is issued by "Cloudflare TLS
Issuing ECC CA 3", which is issued by "SSL.com TLS Transit ECC CA R2". The
failure is likely intermittent (for example the server not always sending
its intermediate certificates), but that is not confirmed. Pinning the one
intermediate named in the leaf (Cloudflare TLS Issuing ECC CA 3) was tested
and does not work: with partial-chain trust off, verification still fails
because the Transit CA above it is missing. The loader therefore uses the
normal `common.http_get` path with default verification, never turns
verification off (a test scans `backend/jobs/` for `CERT_NONE`,
`_create_unverified_context` and `check_hostname = False`), and on a
verification error stops with a message naming the host and the fallback.
**Fallback:** download the workbook in a browser from the "Monthly prices"
link and run the loader with `--xlsx-file`, `--source-url` and
`--downloaded-at`. No page is fetched; `acquisition_method` is
`manual_download`, and the file's SHA-256 and size are recorded.

Known gaps and limits:

- **Latest vintage only.** The workbook is replaced at each release; the
  `published_at` rule bounds when a month first appeared, not when its
  current, revised value appeared. History before our first run is the
  vintage of that run. A thesis limitation.
- **Inferred release rule.** The 10th-of-M+1 rule rests on five observed
  release dates, not a published calendar. A release later than the 10th
  before our first run would go undetected.
- **Third-party vendors.** The Pink Sheet credits Bloomberg, EIG and OPEC
  for Brent; the licence basis is the commodity page's CC BY link, not a
  licence statement in the workbook.
- **Manual downloads** have weaker provenance (no response headers or final
  URL; the download time is as given). They are marked
  `acquisition_method = manual_download`.
- The 2026-11-03 sample in `data/macro/manual/` was used to design the
  checks and is not uploaded.
- `--no-upload` runs read the previous processed file from local disk only,
  as for WDI.

### sbp_documents

Manifest `backend/data_manifests/macro_sbp_documents.json`. FYP-I scope:
Monetary Policy Statements and MPC minutes only, prepared for retrieval with
page-level provenance and an audit of the policy-rate decisions.

| | |
|---|---|
| Purpose | Text corpus for the Macro Agent's retrieval (monetary-policy reasoning and citations), and a table of policy-rate decisions with announcement and effective dates, cross-checked against `macro_policy_rate`. |
| Loader | `backend/jobs/macro_sbp_documents.py`. Run manually after new PDFs are added and before each experiment freeze: `python -m jobs.macro_sbp_documents [--no-upload] [--source-url-statements URL] [--source-url-minutes URL] [--max-chunk-chars N]`. No network request for the PDFs. |
| Source | State Bank of Pakistan Monetary Policy Statements (including the identical `Pr-` press-release copies) and MPC minutes, PDFs **downloaded manually in a browser** from sbp.org.pk, because sbp.org.pk blocks automated requests, into `data/macro/manual/sbp_mps/statements_press/` and `.../minutes/`. `acquisition_method = manual_download`. The optional source URLs are recorded verbatim in the manifest (null when not given). `_download_log.csv` (columns `doc_type`, `decision_or_period_date`, `file_name`, `source_url`, `downloaded_on`, `notes`; matched on `file_name`) is read and copied to raw. Source: the SBP website (sbp.org.pk), downloaded manually by Mahrukh on 2026-11-30; the specific listing page for each file was not recorded. |
| Scope | In: `statements_press` (doc_type `mps`, subtype `decision_statement`) and `minutes` (`mpc_minutes`). Out of scope for this run, counted and logged, not read: `compendium`, `fsr`, `inflation_monitor`, `reports_mpr`, `slides`. Deferred: `MPS-Jan-2015-Eng.pdf` (33-page report with contents, sections and tables; needs a long-report path). |
| Fetch mode | `append_only_snapshot`. Raw PDFs are copied unmodified the first time their SHA-256 is seen. Re-runs skip a hash already processed with the same `extractor_version` and chunk-config hash; a file whose bytes change is a new document and the old version's rows are kept. |
| Location | HF `macro/sbp_documents/`: `raw/fetch_date=D/<run>_<file>.pdf` and `<run>__download_log.csv`, `interim/fetch_date=D/pages-<run>.parquet` (one row per page: pdfplumber raw text, cleaned lines, removed lines, cleaning counts), `processed/chunks.parquet`, `processed/decisions.parquet`, `runs/fetch_date=D/run-<run>.json`, `manifest.json` |
| Format: chunks | One row per chunk: `chunk_id` (SHA-256 prefix, page, position), `doc_id` (`mps:2026-10-26`), `doc_type`, `doc_subtype`, `event_date`, `effective_date`, `published_at`, `published_at_basis`, `source_file`, `source_file_aliases`, `file_sha256`, `pdf_page`, `pdf_page_end`, `position`, `section_heading`, `text`, `extractor_version`, `pdfplumber_version`, `chunk_config_hash`, `raw_file`, `run_id`. |
| Format: decisions | One row per statement: `doc_id`, `file_sha256`, `source_file`, `event_date`, `effective_date`, `decision_body` (`mpc`/`central_board`), `decision` (`unchanged`/`increase`/`decrease`), `rate_after`, `change_bps` (signed), `rate_before_stated`, `decision_text` (verbatim match), `parse_status`, `parse_flags`, `run_id`. Parsed with the regexes documented in the loader (`DECIDED_RE`, `UNCHANGED_RE`, `CHANGE_RE`); a field the text does not state is null and flagged, never computed. |
| Point-in-time key | Statements: `published_at` = `event_date` 23:59:59 Asia/Karachi, stored in UTC, basis `same_day_announcement_inferred` (inferred from PDF creation timestamps on the announcement day, e.g. 16:06 PKT on 2026-01-26; **unverified**). Minutes: `published_at` null, basis `unknown` (minutes appear weeks after the meeting). |
| Coverage | Run 2026-11-30: 49 in-scope files, 45 documents (4 `Pr-` files byte-identical to their `MPS-` file), 688 chunks (`mps` 199 from 25 statements, `mpc_minutes` 489 from 20 minutes), 25 decision rows. Statements: 2015-03-21, 2019-11-22, then 2024-01-29 to 2026-10-26. Minutes: 2024-06-10 to 2026-10-26. |

Cleaning and chunking: `dedupe_chars()`; characters whose text matrix shows
rotation are dropped; U+2010 becomes `-`; U+F0B7 bullets are removed; curly
quotes are kept. Lines on at least two pages and on more than 30% of pages
are removed (running headers and footers), as are page labels (`Page 2`,
`Page 4 of 5`, or a short line ending in one). Lines are grouped with a
1.5 pt vertical tolerance (pdfplumber default 3), because
`MPC-Meeting-held-on-July-30-2025.pdf` draws headings about 2 pt from a body
line and at 3 pt the two interleave character by character. Dates come from
the text, never the file name (the file named `…January_2___2024…` is dated
January 29, 2024): statements "Monetary Policy Statement <Month D, YYYY>";
minutes "HELD [AT KARACHI] ON <WEEKDAY>, <MONTH D[,] YYYY>" (2024 minutes
omit "AT KARACHI"; `MPC-May-5-2025.pdf` omits the comma). A document with no
parseable date stops the run before anything is written. `effective_date`
comes from "with effect from", "effective from" or "w.e.f." (all three occur;
"with effect from" alone would miss 9 of the 11 rate changes). Chunks: one
per numbered paragraph for statements (paragraphs separated by blank-line
gaps when unnumbered, as in Mar 2015); one per paragraph under its heading
for minutes (bulleted decision lines are separate chunks); a paragraph longer
than `max_chars` (2500) is split at sentence ends. No chunk crosses a
document; a chunk may cross a page (`pdf_page` to `pdf_page_end`).

Comparison with `macro_policy_rate` (read-only, run 2026-11-30): 25 of 25
decisions compared. One mismatch: `mps:2026-10-26` states "with effect from
October 27, 2026", but the series dates the change (11.5 → 12) 2026-10-26.
All other rates, bps changes and effective dates agree, including the
reverse-repo era (Mar 2015: 8.5 → 8.0 effective 2015-03-24). One decision is
flagged: `mps:2025-12-15` says "decrease the policy rate by 50 bps w.e.f.
December 16, 2025" without stating the new rate, so `rate_after` is null (the
series shows 10.5 on 2025-12-16).

**Terms and access** (what was read; none of this is permission):

- The sbp.org.pk Disclaimer says the content is general information with no
  warranty, and may be changed or removed without notice. It says nothing
  about copying, storage or automated access.
- The site footer says "Copyright © 2026. All Rights Reserved".
- The Privacy Statement, Disclaimer and footer were read on 2026-12-02.
  robots.txt was requested on 2026-12-02 and blocked by SBP's firewall
  (Access Denied), so its content is unknown.
- sbp.org.pk blocks automated requests; every file was downloaded by hand in
  a browser and no job requests sbp.org.pk.

SBP terms (read 2026-12-02): The Privacy Statement, Disclaimer and footer were
read. The Privacy Statement covers visitor data and personal information only.
The Disclaimer says content is for general information, carries no warranty,
and may be changed or removed at any time. Neither addresses copying, storage,
automated access or redistribution. The footer reads 'Copyright © 2026. All
Rights Reserved'; no separate licence or reuse policy was found. robots.txt
could not be retrieved (blocked by SBP's firewall on 2026-12-02), so its
content is unknown. The PDFs were downloaded manually, not by an automated
fetcher. No restriction was found and no permission was granted. The
documents are stored in a private Hugging Face dataset with team access only
and are not redistributed.

Handling: private HF dataset, non-commercial academic use, never
redistributed.

Known gaps and limits:

- **Statements:** nothing between Nov 2019 and Jan 2024; before that only
  Mar 2015 and Nov 2019 (plus the deferred Jan 2015 report).
- **Minutes:** only from Jun 2024.
- **Publication dates unverified.** Statements use an inferred same-day rule;
  minutes have none. Source is the SBP website (sbp.org.pk), downloaded
  manually by Mahrukh on 2026-11-30; the specific listing page for each file
  was not recorded.
- **Policy-rate dates:** 10 of the 11 rate changes match `macro_policy_rate`;
  Oct 2026 is stated effective 2026-10-27 but dated 2026-10-26 in EasyData
  (cause unconfirmed).
- The decision regexes cover the phrasings in this corpus; a new phrasing is
  flagged with null fields, not guessed.
- Text extraction quality was reviewed by sampling; tables and charts are not
  in scope for these two folders.
