# Session 2026-11-29 — Risk Profiler Agent (first version)

**Who:** Maryam Asif

Starts Maryam's agent work after the shared contracts were merged
(falahhilal/Multi-Agent-Financial-Advisor#15, Falah). Previous news-stream
worklog: [2026-11-20-maryam-nation-archive.md](2026-11-20-maryam-nation-archive.md).

## Decisions taken

All by Maryam; each still open to team review.

1. **Constraints come from a fixed rule table, not a language model.** The
   Risk Profiler scores willingness and capacity to take risk, takes the
   lower of the two levels and looks up the limits (Rule 3). No model or
   API key is needed for this version. Rules in `docs/risk-profiler.md`.
2. **The explanation is a template** filled with the computed values. A
   model-written explanation can be added once the team picks a model
   (`plan.md` 2.1), restating only numbers the module returned.
3. **Limits per level:** shares at most 30 / 60 / 85%, one company at most
   5 / 10 / 15%, one sector at most 15 / 25 / 35% (conservative / moderate /
   aggressive). The moderate row matches the 60/40 fixed-rule baseline.
4. **`min_liquidity_pct` = 100 - `max_equity_pct`**, because the universe is
   shares plus CASH and the contract does not allow the two to add up to
   more than 100%.
5. **Beginners are held at moderate.**
6. **Behavioural flags use a fixed list of 7 names** (`BEHAVIORAL_FLAGS` in
   the code), although the contract accepts any text.

## Work done

All by Maryam, on branch `maryam/risk-profiler` (from `main` at `70a6533`):

- `backend/app/agents/risk_profiler.py`: `run(RiskProfilerInput) ->
  RiskProfilerOutput`, `assess()` for the intermediate scores, rules
  version `risk-rules-v1`.
- `backend/tests/agents/test_risk_profiler.py`: all 3,888 answer
  combinations (with loss limits on both sides of each threshold) give valid
  constraints; same answers give the same output; one answer made safer
  never gives more shares or less cash (RQ3 monotonicity); capital and
  holdings never reach the output.
- `backend/tests/isolation/test_profile_isolation.py`: the first Rule 1
  invariant test. Only the Risk Profiler and onboarding may import the
  questionnaire models; includes a check that the test catches a leak.
- `docs/risk-profiler.md`: the rules, limits, flags and tests.
- Checks: `pytest tests` from `backend/` 611 passed; black, ruff clean;
  mypy `--strict` clean on `app/agents`.

## Problems found

- Over all answer combinations, 55% come out conservative, 43% moderate and
  only 2% aggressive. Aggressive needs high scores on both willingness and
  capacity. Deliberately cautious, but the thresholds may need tuning before
  the RQ3 profiles are chosen.
- The contracts have no field for the rules version or for which agent
  version produced an output (Rule 4). `RULES_VERSION` exists in code only.
- `behavioral_flags` is free text in the contract; a fixed list in the
  schema would let the Portfolio Constructor rely on the names.
- `RiskProfilerOutput` requires constraints even when `status` is
  `failed`; this version never returns `failed` (it raises instead).

## Still open

- Team review of the rules and limits (Falah, Mahrukh).
- ADR-0005 (drop FinBERT) is still Proposed while FinBERT is now on
  Maryam's task list; the team to confirm and update its status.
- ADR-0006 (shared MarketView, tie-breaker in quant) awaits team approval;
  the Debate Agent depends on it.
- The onboarding endpoint and orchestration state that call the Risk
  Profiler do not exist yet.

## Next session should

1. Open a PR for the Risk Profiler and ask Falah and Mahrukh to review the
   rule table.
2. Start the FinBERT work: score the full news archive, do the 60-article
   spot-check, tag articles with companies and sectors.
3. Raise the contract gaps above with Falah.

---

# Later on 2026-11-29 — FinBERT over the full archive; company and sector tags

**Who:** Maryam Asif

Branch `maryam/finbert` (from `main` at `dc04460`, after
falahhilal/Multi-Agent-Financial-Advisor#18 merged the Risk Profiler).

## Decisions taken

All by Maryam; open to team review.

1. **Score every news dataset with text**, including the GDELT full text and
   The Nation archive; skip rows whose `status` is not `ok`. The scores carry
   `first_public_at` as the point-in-time key (Rule 6).
2. **Tag articles by keyword rules** (`jobs/config/news_tags.yaml`,
   `tags-v1`) checked against `psx_v1.yaml`, not by a model. Company names
   are matched case-insensitively; tickers only in capitals, and not in lines
   written mostly in capitals.
3. **Record headline tags separately** (`title_tickers`, `title_sectors`)
   after finding that most company tags come from daily market reports.
4. **The spot-check sheet is blind and samples only what the Sector Analyst
   will use**: market-relevant articles with text, 20 per FinBERT label.

## Work done

All by Maryam:

- `e2b3436` `jobs/news_finbert.py`: two new sources, `status` filter,
  `first_public_at`; `jobs/news_tags.py` and `jobs/config/news_tags.yaml`
  (new dataset `news_ticker_tags`), with tests.
- Headline tags; spot-check sheet moved into `news_tags`.
- FinBERT run 2026-11-29: 26,327 new scores, 31,730 in total (negative
  12,440, positive 11,037, neutral 8,253). HF revision `3d49e285`.
- Tagging run: 31,735 rows, 22,946 distinct articles, 12,349
  market-relevant, 6,402 naming a universe company, 342 with one in the
  headline. HF revision `69aae965`.
- `docs/data-sources.md`: FinBERT entry updated; `news_ticker_tags` added.
- Checks: `pytest tests` from `backend/` 633 passed; ruff, black and mypy
  `--strict` clean on the changed job files.

### Datasets touched

| Dataset | Range (first public) | Rows | Gaps / notes |
|---|---|---|---|
| `news_finbert_sentiment` | 2016-01-11 to 2026-11-29 | 31,730 | 167 rows not `ok` skipped; 5 Urdu Aaj rows excluded; spot-check not done |
| `news_ticker_tags` (new) | 2016-01-11 to 2026-11-29 | 31,735 | fewest articles: GATM 71, NETSOL 136, FATIMA 160, NCL 179 |
| sources (read only) | | RSS 5,303; Aaj 418; GDELT index 8,983; GDELT text 8,946; Nation 8,252 | |

## Problems found

- **Company-specific news is thin.** Over ten years only 342 articles have a
  universe company in the headline; most company tags are passing mentions
  in market reports, whose sentiment is the market's, not the company's. The
  Sector Analyst should lean on sector-level news and headline tags.
- The first spot-check sample (in the FinBERT job) was mostly non-market and
  headline-only rows; replaced.
- The same article scored from its headline (GDELT index) and from its text
  can get different labels; headline-only inputs are more often neutral.
- `market_relevant` is loose: any mention of the stock exchange counts.
- The jobs folder has lint errors in the company files (not changed here).

## Still open

- **Maryam to label the 60-article sheet** (`news/tags/tags-v1/
  spotcheck_blind.csv`), then compare with `spotcheck_key.csv`.
- ADR-0005: team to confirm FinBERT stays and update its status.
- Tell Falah about `news_ticker_tags` for the Sector Analyst, including the
  "mentioned vs about" caveat.
