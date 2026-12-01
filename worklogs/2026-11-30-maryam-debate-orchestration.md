# Session 2026-11-30 — Debate Agent and central orchestration

**Who:** Maryam Asif

Integration split proposed by Maryam on 2026-11-29, after Falah offered to
take the frontend integration: Maryam the central orchestration, Mahrukh the
backend API, Falah the frontend integration, end-to-end testing per layer.
Not yet confirmed by Falah and Mahrukh. Submission is on 2026-12-05.
Previous worklog: [2026-11-29-maryam-risk-profiler.md](2026-11-29-maryam-risk-profiler.md).

## Decisions taken

All by Maryam; open to team review.

1. **The debate is run by code; the model only writes each side's
   arguments.** Only propositions the Macro and Sector views disagree on are
   debated (six sectors plus the overall view). Round 1 positions, round 2
   forced rebuttals with one re-prompt for a violation, round 3 final stances
   with updated confidence; three rounds at most.
2. **A proposition is resolved only when both final stances agree.** Other
   sectors go to `unresolved_sectors` (with a `neutral` placeholder) for
   quant's tie-breaker, as ADR-0006 (Proposed) describes. Confidences are
   averaged by code.
3. **Each side may cite only its own agent's sources**; the debate adds no
   data.
4. **The Debate uses the same model set-up as the Sector Agent** (Groq via
   the OpenAI-compatible API, `GROQ_MODEL`), injected so tests run offline.
   Prompt versioned in `app/agents/prompts/debate_side_v1.md`.
5. **`DebateArgument` gains optional `topic`, `stance`, `confidence_score`**
   so the debate record shows what was argued and the round-3 confidence.
6. **The pipeline never touches the questionnaire.** Onboarding seals it into
   two zero-argument steps; the market side gets a view holding the date
   only.
7. **`RunResult` (`app/schemas/run.py`) is proposed as the finished-run
   format** for the API and frontend.

## Work done

All by Maryam, on `maryam/debate-agent` and `maryam/orchestration` (stacked):

- `80183d4` `app/agents/debate.py`, prompt file, 9 tests
  (`tests/agents/test_debate_agent.py`); schema fields;
  `docs/agent-contracts.md`.
- `app/orchestration/` (`state.py`, `pipeline.py`, `investor.py`) and
  `app/schemas/run.py`; 8 tests (`tests/orchestration/test_pipeline.py`):
  a full run with the real Risk Profiler and Debate Agent and fake Macro,
  Sector and Constructor; Macro and Sector proven to run in parallel; a
  failed step stops the run; the run record round-trips as JSON; Rule 1
  checks on what the market side and the Debate receive.
- `tests/isolation/test_profile_isolation.py`: `orchestration/investor.py`
  added as the onboarding module allowed to import the questionnaire.
- Checks: `pytest tests` from `backend/`: 632 passed, 8 failed (all in
  `tests/agents/test_sector_agent.py`, failing the same way on `main`;
  see below). ruff, black and mypy `--strict` clean on the new files.

## Problems found

- **Falah's 8 Sector Agent tests fail on `main` in this environment**
  (Pydantic 2.13): the fixtures pass a `MarketView` object where the draft
  model expects `DraftMarketView`. Probably passes on an older Pydantic.
  Not changed here; reported to Falah.
- The contract cannot express an unresolved overall market view; the Debate
  writes `hold` and a warning.
- No real model call has been made yet: there is no Groq key in this
  environment, and the Macro Agent and Portfolio Constructor are not on
  `main` yet.

## Still open

- Team review of ADR-0006, the debate resolution rule and `RunResult`.
- Mahrukh's API to call `run_pipeline` and stream `on_event` step records.
- Plug in the real Macro Agent, Portfolio Constructor and the point-in-time
  input builders when they exist; then a real end-to-end run with Groq.
- FinBERT: Maryam's 60-article spot-check labels; FinBERT PR after that.

## Next session should

1. Open the PR (Debate + orchestration) and ask Falah and Mahrukh to review.
2. Agree `RunResult` with Mahrukh (API) and Falah (frontend).
3. Run the pipeline end to end with the real agents and a Groq key.

---

# Later on 2026-11-30 — News evidence for the Sector Agent

**Who:** Maryam Asif

Debate and orchestration merged as falahhilal/Multi-Agent-Financial-Advisor#20.
Branch `maryam/news-evidence` (from `main` at `ed3018e`).

## Decisions taken

All by Maryam; open to team review.

1. **Point-in-time cutoff: the start of the as-of day in Pakistan time.** A
   run dated D sees only news first public before D (Rule 6).
2. **Articles are chosen by mention, not by headline.** Headline sector tags
   give 0 to 2 articles a month; mention tags give 26 to 39 per 30-day window
   in 2018-2024. Most are daily market reports; the headline shows the agent
   which. At most 15 newest articles per sector, 30-day window.
3. **Tickers are passed only when their sectors equal the article's
   sectors**, because the Sector Agent drops items whose ticker and sector
   tags disagree.

## Work done

All by Maryam:

- `app/data/news.py`: `news_evidence(rows, as_of_date, ...)` returns
  `NewsSentimentItem`s and `SourceCitation`s for `SectorAgentInput`;
  `download_news_tags(revision)` reads `news/tags/tags-v1/tags.parquet`
  from the private HF dataset; `universe_ticker_sectors` reads
  `psx_v1.yaml`.
- `tests/data/test_news_evidence.py` (8 tests), including one that runs the
  output through `SectorAgentInput` and the Sector Agent's evidence step.
- Real data: 33, 34, 26 and 39 articles for 1 June of 2018, 2020, 2022 and
  2024; 9 for 1 November 2026.
- Checks: `pytest tests` 640 passed, 8 failed (the Sector Agent tests that
  fail on `main` too); ruff, black, mypy `--strict` clean on `app/data`.

## Problems found

- Recent months are thinner (9 articles for October 2026).
- One RSS article has no publication date; it is skipped.
- The dataset this reads (`news_ticker_tags`) is built by the jobs on
  `maryam/finbert`, which is not merged yet.

## Still open

- Falah to call `news_evidence` when building `SectorAgentInput` (with his
  company data).
- FinBERT PR after the spot-check.

---

# Later on 2026-11-30 — First real end-to-end run

**Who:** Maryam Asif

News evidence merged as falahhilal/Multi-Agent-Financial-Advisor#21.
Branch `maryam/e2e-demo` (from `main` at `fa427ae`).

## Decisions taken

All by Maryam.

1. **The demo uses clearly labelled placeholders for the two agents not yet
   on `main`**: a neutral Macro view and an all-cash Portfolio Constructor
   (valid for any constraints; no allocation logic invented). Company input
   has no prices yet. Every placeholder is named in `component_versions`.
2. **Model: `openai/gpt-oss-120b` on Groq**, the model in `.env.example`.
3. **3 news articles per sector in the demo**, because Groq's free tier
   allows 8,000 tokens a minute and the Sector Agent repeats each article in
   every sector it is tagged with.

## Work done

All by Maryam:

- `backend/scripts/run_pipeline_demo.py`: runs the pipeline for an as-of
  date and saves the `RunResult` JSON.
- Debate Agent fixes found by the real run: the draft topic is one flat list
  (Groq's structured output rejected a union of literal types); up to 8
  retries on Groq rate limits. Test added for the flat list.
- **Run for 2024-06-03 succeeded, all five steps.** Real Risk Profiler
  (synthetic moderate investor), real Sector Agent on 8 real news articles,
  real Debate Agent (24 arguments over 3 rounds, no protocol violations),
  placeholders for Macro and Constructor. Sector Agent: Oil & Gas and
  Fertilizer underweight, Cement and Textile overweight, Banks and Tech
  neutral. The placeholder Macro view is neutral, so 4 sectors were debated;
  neither side changed its stance, so all 4 went to the tie-breaker. The
  debate took 2.5 minutes, mostly waiting on rate limits.
- Checks: `pytest tests` 641 passed, 8 failed (the Sector Agent tests that
  fail on `main` too); ruff, black, mypy `--strict` clean on changed files.

## Problems found

- **Unsupported reasons in the debate.** The placeholder Macro side, with no
  real evidence, argued "macro data indicate balanced demand and supply".
  The Sector side's "infrastructure spending is accelerating" also needs
  checking against its cited article. This is what the claim checker
  (Rule 2) must catch and RQ1 measures.
- **Runs are not repeatable.** The Sector Agent gave different stances for
  the same data in different runs at temperature 0 (e.g. Fertilizer neutral
  in one run, underweight in another). The evaluation needs repeated runs.
- The first attempts failed (and were recorded as failed) on Groq's
  8,000-tokens-a-minute limit (Sector request 14,465 tokens with 15 articles
  per sector) and on the structured-output issue above.

## Still open

- Replace the placeholders with Mahrukh's Macro Agent and Portfolio
  Constructor, and add company prices to the Sector input (Falah).
- The claim checker (Rule 2) is not built.

---

# Later on 2026-11-30 — FinBERT PR; ADR-0005 withdrawn

**Who:** Maryam Asif

End-to-end demo merged as falahhilal/Multi-Agent-Financial-Advisor#22.

## Decisions taken

1. **ADR-0005 (drop FinBERT) withdrawn** (Maryam). The team's work division
   keeps FinBERT sentiment as Maryam's task, so proposal FR-05 stands.
   Reasoning recorded in the ADR.
2. **The FinBERT branch goes to a PR now, before the hand check** (Maryam):
   `main` already reads the `news_ticker_tags` dataset (news evidence and
   the demo), but the jobs that build it were only on `maryam/finbert`.
   The 60-article check follows in a separate PR.

## Work done

All by Maryam, on `maryam/finbert`:

- Merged `main` (`79a4f2b`) into the branch; no conflicts.
- `docs/adr/0005-drop-finbert-sentiment.md`: status Withdrawn, with a
  withdrawal section. `docs/data-sources.md` FinBERT entry updated.
- Checks: `pytest tests` 663 passed, 8 failed (the Sector Agent tests that
  fail on `main` too).

## Still open

- Maryam to label `spotcheck_blind.csv`; report agreement with FinBERT.
- `CLAUDE.md` and `AGENTS.md` (Falah's) still say ADR-0005 is Proposed;
  Falah to update them.

---

# Later on 2026-11-30 — Write-up for the FYP-I submission

**Who:** Maryam Asif

FinBERT merged as falahhilal/Multi-Agent-Financial-Advisor#23.

## Work done

- `docs/maryam-components.md` (Maryam): summary of Maryam's components for
  the 2026-12-05 submission (news data, FinBERT and tags, Risk Profiler,
  Debate Agent, orchestration, news evidence, the first end-to-end run and
  its findings, limitations). Numbers taken from the committed manifests,
  tests and worklogs; the RSS count (5,303) is the live count read by the
  FinBERT run on 2026-11-29, because the committed RSS manifest is stale
  (299 rows, 2026-11-09).

## Problems found

- `backend/data_manifests/news_rss_articles.json` in git is stale: the
  hourly job updates the data on HF but the manifest is not committed back.
