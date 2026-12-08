# Maryam Asif: components and results (FYP-I, December 2026)

This document summarises the parts of the system built by Maryam Asif, for
the FYP-I submission. Every number comes from a committed manifest, test or
worklog. Details: `docs/data-sources.md` (datasets), `docs/risk-profiler.md`
(Risk Profiler), `docs/agent-contracts.md` (contracts and pipeline), and
Maryam's worklogs in `worklogs/`.

## Summary

| Component | Code | Tests | Merged |
|---|---|---|---|
| News and text data collection | `backend/jobs/news_*.py`, `backend/jobs/common.py` | 107 (news jobs and shared helpers) | PRs #10, #11, #14 and earlier |
| FinBERT sentiment and company/sector tags | `backend/jobs/news_finbert.py`, `backend/jobs/news_tags.py` | 24 | #23 |
| Risk Profiler Agent | `backend/app/agents/risk_profiler.py` | 10, plus 2 isolation | #18 |
| Debate Agent | `backend/app/agents/debate.py` | 10 | #20, #22 |
| Central orchestration | `backend/app/orchestration/` | 8 | #20 |
| News evidence for the Sector Agent | `backend/app/data/news.py` | 8 | #21 |
| End-to-end demo run | `backend/scripts/run_pipeline_demo.py` | (run, below) | #22 |
| Groq fixes for the Macro Agent and Portfolio Constructor (found in the live run) | `backend/app/agents/macro.py`, `backend/app/agents/portfolio_constructor.py` | tests added by Mahrukh in #32 | #31 |

PR numbers refer to `falahhilal/Multi-Agent-Financial-Advisor`.

## 1. News and text data

All data is stored in the team's private Hugging Face dataset under `news/`;
code, manifests and worklogs are in git. Every scraper respects robots.txt,
waits between requests and identifies itself as an academic project.

| Dataset | What it holds | Size |
|---|---|---|
| `news_rss_articles` | Hourly archive of 9 business feeds (Dawn, The Express Tribune, Business Recorder, The Nation, and others), started November 2026 | 5,303 articles by 2026-11-29 |
| `news_gdelt_index` | Historical PSX/KSE-100 articles found through GDELT, 2017 onward | 8,946 links |
| `news_gdelt_fulltext` | Text of those articles, from the publishers' sites | 8,781 with text |
| `news_nation_archive` | The Nation's market articles from its daily sitemaps, 2017-01-01 to 2026-11-19 | 8,250 with text (543,422 links indexed) |
| `news_aaj_psx_archive` | Aaj News PSX archive | 418 articles |

Point in time: every article has a `first_public_at` date (the earliest date
it is known to have been public), so a back-test never sees news before it
was published.

Not collected, by decision:

- **PSX announcements and KSE-100 levels**: the written PSX permission the
  team reports covers prices, corporate actions and company fundamentals,
  not announcements, filings or index levels (`docs/data-sources.md`).
- **NewsAPI and GNews**: checked in November 2026 and not adopted. NewsAPI's
  terms do not allow its results to be published, so the comparison stays
  in the team worklog (`worklogs/2026-11-17-maryam-news-api-coverage.md`).

## 2. FinBERT sentiment and company/sector tags

- **FinBERT** (`ProsusAI/finbert`, pinned revision) scores 31,730 articles:
  12,440 negative, 11,037 positive, 8,253 neutral.
- **Tags**: each article is tagged with the universe companies and sectors
  it mentions, by rules in `backend/jobs/config/news_tags.yaml`, checked
  against `backend/universe/psx_v1.yaml`. Of 22,946 distinct articles,
  12,349 are about the market and 6,402 name a universe company.
- **Finding**: company-specific news is thin. Only 342 articles in ten years
  name a universe company in the headline; most company mentions come from
  daily market reports, whose sentiment is the market's mood, not the
  company's.
- **Validation**: FinBERT is not trained on Pakistani news, so Maryam
  hand-labelled 60 market articles blind (20 per FinBERT label, FinBERT's
  answers hidden). FinBERT agreed on 43 of 60 (71.7%, 95% CI 59% to 82%;
  Cohen's kappa 0.575, moderate). It is best on positive news (precision
  0.85) and weakest on neutral (0.60), and it sometimes reverses the
  direction of daily market reports ("Stock market gains 591.78 points"
  labelled negative). So FinBERT is useful supporting context but not
  reliable alone, which is how the Sector Agent's prompt treats it.
- ADR-0005 (drop FinBERT) was proposed and then withdrawn on 2026-11-30,
  because the team kept FinBERT.

## 3. Risk Profiler Agent

The only agent that reads the investor's answers (CLAUDE.md Rule 1). It turns
them into hard limits, using a fixed rule table, not a language model
(Rule 3), so the same answers always give the same limits.

1. **Willingness** to take risk (risk tolerance, reaction to a 20% loss,
   goal) and **capacity** (time horizon, liquidity need, maximum acceptable
   loss) are each scored 0 to 6.
2. Each score maps to a level; the investor gets the **lower** of the two.
   Beginners are held at moderate.
3. The level sets the limits:

| Level | Max in shares | Min in cash | Max per company | Max per sector |
|---|---|---|---|---|
| conservative | 30% | 70% | 5% | 15% |
| moderate | 60% | 40% | 10% | 25% |
| aggressive | 85% | 15% | 15% | 35% |

Seven behavioural flags (for example `panic_selling_risk`,
`appetite_exceeds_capacity`) and a plain-English explanation built from the
computed numbers.

Tested on all 3,888 answer combinations: every one gives valid limits, and
making any single answer safer never gives more shares or less cash (the
monotonicity check behind RQ3). Over all combinations, 55% of answers come
out conservative, 43% moderate and 2% aggressive.

## 4. Debate Agent

Compares the Macro and Sector agents' market views and debates only where
they disagree: each of the six sectors (overweight, neutral or underweight)
and the overall market (reduce, hold or increase). The protocol is run by
code; the language model only writes each side's arguments.

- **Round 1**: each side argues for its own view.
- **Round 2**: each side must reply to the other side's arguments. A reply
  that answers nothing, or restates the side's own round-1 claim, gets one
  re-prompt; if it is still wrong it is dropped and recorded.
- **Round 3**: each side gives a final view and a new confidence score.
- **Hard cap of three rounds.**
- **Resolution, in code**: a sector is decided only if both final views
  agree. Otherwise it is passed to the deterministic tie-breaker in quant
  (ADR-0006).

Each side may cite only its own agent's sources, and the Debate never
receives investor data. It uses Groq (`openai/gpt-oss-120b`), the same set-up
as the Sector Agent; its prompt is a versioned file
(`backend/app/agents/prompts/debate_side_v1.md`).

## 5. Central orchestration

`run_pipeline` runs one recommendation:

1. Risk Profiler (first, so the limits exist before any market opinion);
2. Macro and Sector agents in parallel;
3. Debate;
4. Portfolio Constructor (with quant's tie-breaker).

Every step is recorded (status, start and end time) and can be streamed for
the live trace. A failed step stops the run and is recorded; nothing is
retried. Each run records the git version, universe version and component
versions (Rule 4). The finished run (`RunResult`, `backend/app/schemas/run.py`)
is the format the API and frontend use.

**Isolation (Rule 1)**: the Macro and Sector inputs are built from a view
that holds the date only. The pipeline code never imports the
questionnaire: onboarding seals the answers into two steps, and the capital
and holdings go only to quant. Tests check that no agent's input contains
investor data.

## 6. News evidence for the Sector Agent

For a given date, `news_evidence` gives the Sector Agent the news it may
see, in its input format:

- only articles first public before that date (Pakistan time), from the
  previous 30 days;
- market articles with a FinBERT score and at least one sector tag, the
  newest per sector;
- each with a source citation (publisher, link, date).

On real data a 30-day window gives 26 to 39 articles for dates in 2018-2024,
covering all six sectors.

## 7. End-to-end runs (2024-06-03)

All runs use the date 2024-06-03, a synthetic moderate investor and Groq
(`openai/gpt-oss-120b`, free tier).

### First run (2026-11-30): Macro and Constructor as placeholders

The full pipeline ran on real news with real model calls: the Risk Profiler
(synthetic moderate investor), the Sector Agent (Falah) on 8 real articles,
and the Debate Agent. The Macro Agent and Portfolio Constructor were labelled
placeholders, because they were not yet merged.

All five steps succeeded. The Sector Agent rated Cement and Textile
overweight, Oil & Gas and Fertilizer underweight, Banks and Technology
neutral. The placeholder Macro view was neutral, so four sectors were
debated; 24 arguments over three rounds, no protocol violations; neither
side changed its view, so all four went to the tie-breaker.

**Findings**

1. **The model gives unsupported reasons when its evidence is thin.** The
   placeholder Macro side, which had no real evidence, argued "macro data
   indicate balanced demand and supply". This is what the claim checker
   (Rule 2) must catch and what RQ1 measures.
2. **Runs are not repeatable.** The Sector Agent gave different views for
   the same data in different runs at temperature 0. The evaluation needs
   repeated runs per configuration.

The real run also found two problems, now fixed: Groq rejected part of the
Debate's answer format, and Groq's free tier allows 8,000 tokens a minute,
so the Debate now waits and retries.

### Second run (2026-12-04): real Portfolio Constructor, placeholder Macro

With Mahrukh's Portfolio Constructor in place of the placeholder, all five
steps succeeded: 18 stocks, 59.94% in shares (limit 60%), 40.06% cash, for
PKR 1,000,000. This time the placeholder Macro side conceded in round 3, so
all five debated propositions were resolved toward the Sector view, unlike
the first run: more evidence for finding 2.

It also found that the Constructor's model call always failed on Groq, so
its fallback text was used and the model-written explanation (RQ2) never
ran (fixed below).

### Third run (2026-12-05): all five real agents

With Mahrukh's Macro Agent and Portfolio Constructor merged (PR #30),
the live run showed two Groq problems, which Maryam fixed (PR #31):

1. **Macro reply cut off.** The Macro Agent's reply ran out of tokens
   before the required fields (Groq 400, "max completion tokens reached").
   `reasoning_effort="low"` was set only in the Macro-only test script; it
   is now set in the agent itself.
2. **Constructor explanation always rejected.** `rationales` was a
   dictionary, and Groq's strict output format needs every object to list
   its fields. It is now a list of `{ticker, rationale}` items, so the
   model-written explanation can run. Mahrukh added tests for both fixes
   and named duplicate tickers in the fallback text (PR #32).

With both fixes, the run with all five real agents succeeded. Its output
was not saved, so no figures from it are reported; the fourth run below
repeats it with the output saved.

### Fourth run (2026-12-05): all five real agents, output saved

Run `8da846d3ad124cd9959442331b9778ae`, git `5e2aeb2`, universe `psx_v1`,
`--per-sector 3`; prompts `macro_v2`, `debate_side_v1`,
`portfolio_constructor_v1`; embeddings all-MiniLM-L6-v2 (`macro_sbp`
index: 688 chunks, 199 retrievable). All five steps succeeded in 4 min 40 s
(Debate 3 min 21 s, because of Groq's free-tier limit). The `RunResult`
JSON is kept outside git (data rule).

- **Risk Profiler**: moderate; at most 60% in shares, at least 40% cash.
- **Sector Agent** (8 news articles): Cement overweight; Oil & Gas and
  Fertilizer underweight; Banks, Technology and Textile neutral; overall
  hold.
- **Macro Agent** (12 indicators, 9 citations): hawkish, confidence 0.68;
  Banks, Oil & Gas and Fertilizer overweight; Textile underweight; Cement
  and Technology neutral; overall hold. The claim checker (block mode)
  removed 2 of its 7 findings (finding 3).
- **Debate**: the two views agreed on 2 of 7 propositions (Technology and
  overall). The other 5 were debated over three rounds, 30 arguments, no
  protocol violations; **neither side changed its view on any of them**, so
  all 5 went to the tie-breaker. The tie-breaker took the side with less in
  shares each time: Sector's view for Banks, Oil & Gas and Fertilizer,
  Macro's for Cement and Textile.
- **Portfolio Constructor**: 18 stocks, **44.88% in shares, 55.12% cash**,
  for PKR 1,000,000. With an overall view of hold, quant puts 75% of the
  60% ceiling (45%) into shares; rounding each stock down to 0.01% leaves
  44.88%. By sector: Banks, Cement and Technology 9.00% each (neutral),
  Fertilizer 6.30%, Oil & Gas 6.09%, Textile 5.49% (underweight).
- **The model-written explanation now runs**: 19 of 20 text fields kept
  the model's text. One (the debate summary) fell back to the fixed text,
  because the model wrote the number "two" as a word, which the check does
  not accept.

**More findings**

3. **The claim checker blocks some correct sentences.** It counts digits
   inside names as numbers: "Broad money (M2) expanded 15.02417663 percent"
   was blocked because "2" (from M2) is not in the cited data, and "the
   10year Treasury yield 4.51 percent" because of "10". The actual figures
   (15.02417663, 5.33, 4.51) were found in the cited data. This is the
   documented rule in `app/grounding/claim_extractor.py`, so these are
   false positives of the rule, not hallucinations; they matter for the
   blocked-claim rate (RQ1) and should be counted separately in the manual
   check.
4. **The debate rarely changes minds.** In the first and fourth runs
   neither side changed any view in rounds 2 and 3, so every disagreement
   went to the tie-breaker. Only the placeholder Macro side in the second
   run conceded. With real agents on both sides, the result is decided by
   the tie-breaker rule more than by argument. (Updated by the repeated
   runs below: the debate sometimes resolves, always toward Sector.)

### Repeated runs (2026-12-06): three more with all five real agents

Same date, settings and investor as the fourth run, at git `610aed0`,
which includes Falah's clearer Sector citation rules (PR #35); the fourth
run used the earlier Sector prompt. Runs `c68d5314`, `ceb0ea31`,
`5082c57f`; all succeeded, in 4 min 16 s to 5 min 6 s. All four saved runs
are backed up in the HF dataset under `pipeline_runs/`.

| | Run 4 (`8da846d3`) | Run 5 (`c68d5314`) | Run 6 (`ceb0ea31`) | Run 7 (`5082c57f`) |
|---|---|---|---|---|
| Macro stance | hawkish | neutral | neutral | hawkish |
| Macro views that differ from run 4 | | Banks, Fertilizer, Textile | Banks, Fertilizer, Textile | Banks, Fertilizer |
| Propositions debated / resolved | 5 / 0 | 4 / 0 | 4 / 1 | 5 / 2 |
| In shares / cash (%) | 44.88 / 55.12 | 44.88 / 55.12 | 44.88 / 55.12 | 44.91 / 55.09 |
| Cement / Banks / Textile (%) | 9.00 / 9.00 / 5.49 | 9.42 / 5.43 / 9.42 | 9.24 / 5.76 / 9.24 | 12.93 / 5.67 / 5.67 |
| Macro claims blocked | 2 | 4 | 4 | 4 |
| Model-written explanation | 19 of 20 | 19 of 20 | 19 of 20 | 20 of 20 |

5. **What varies is the Macro Agent and the debate, not the Sector
   Agent.** With the same 8 articles, the Sector view was the same in all
   four runs (Cement overweight; Oil & Gas and Fertilizer underweight; the
   rest neutral; overall hold), before and after the prompt change. The
   Macro view changed for 2 or 3 sectors between runs, and its stance
   switched between hawkish and neutral; runs 5 and 6 gave identical Macro
   output. Both agents said "hold" overall every time, so the share of
   money in stocks stayed at 45% before rounding; only the split between
   sectors moved (Cement 9.00% to 12.93%).
6. **The debate resolves sometimes, always toward Sector.** Over the four
   runs, 18 propositions were debated and 3 resolved (Fertilizer in run 6;
   Cement and Fertilizer in run 7); in all three the Macro side moved to
   the Sector view. The other 15 went to the tie-breaker.
7. **Only 1 of the 14 blocked claims was a real error.** Of the 14 Macro
   claims blocked across the four runs:
   - 8 were blocked only because of digits in names (M2, 3-month, 10-year;
     finding 3).
   - 4 gave a correct figure rounded (15.0% for 15.02417663%, US$9,244.22
     for 9,244.222526 million), which the checker treats as a different
     number.
   - 1 attributed a statement to "SBP's monetary policy committee". The
     cited passage (SBP monetary policy statement, 18 March 2024) does
     support it: "The MPC noted … moderate pick-up in economic activity …
     the external current account balance is turning out better … inflation
     expectations … have also inched up". It was blocked only because the
     passage writes "MPC", not "SBP" or "Monetary Policy Committee". This is
     the checker's known acronym-versus-full-name false positive (case c36
     in the labelled test set).
   - 1 gave the correct USD/PKR rate but cited the dollar index instead.
     This is the only real error, and it is a citation error, not a made-up
     figure.

   The four runs had at least 41 numeric or attributed Macro claims. So at
   most 34% were blocked, but at most 2.4% were real errors. "At least"
   because a finding dropped by a block takes its passing claims with it,
   and the claim registry was not saved. The blocked-claim rate therefore
   overstates errors about fourteen-fold, which matters when it is reported
   alongside RQ1. (Corrected 2026-12-06: this finding first counted the MPC
   claim as unsupported, giving 2 real errors; its cited passage was then
   checked.)

## 8. Limitations and open items

- The FinBERT hand check has one annotator; a second would allow an
  inter-annotator agreement figure.
- Four saved runs for one date and one investor; more dates and the other
  investor profiles are needed before any variation figure is reported.
- The claim checker blocks correct sentences. Three causes:
  - digits inside names such as M2 or 10-year (finding 3);
  - rounded figures;
  - a source written as an acronym in the passage (MPC) but named in full
    in the claim (finding 7).

  13 of the 14 blocks in the saved runs were of these kinds.
- The demo gives the Sector Agent no company prices (the agent accepts
  them; the demo passes the company list only).
- The claim checker (Rule 2, Mahrukh's `app/grounding`) is applied only to
  the Macro Agent; the Sector, Debate and Constructor text is not yet
  checked.
- News coverage is thinner in recent months (9 articles for October 2026),
  and the archive cannot be re-fetched later, so it must be backed up.
- ADR-0006 (shared market view, tie-breaker in quant) and the `RunResult`
  format still need the team's approval.
