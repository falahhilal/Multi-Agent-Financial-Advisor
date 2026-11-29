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
