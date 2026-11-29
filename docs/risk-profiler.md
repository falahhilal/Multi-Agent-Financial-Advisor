# Risk Profiler: how answers become constraints

Owner: Maryam. Code: `backend/app/agents/risk_profiler.py` (rules
`risk-rules-v1`). Contracts: `RiskProfilerInput` and `RiskProfilerOutput` in
`backend/app/schemas/risk_profiler.py`.

The Risk Profiler is the only agent that reads the investor's answers
(CLAUDE.md Rule 1). It turns them into hard limits for portfolio
construction. Every number comes from the rule table below, not from a
language model (Rule 3), so the same answers always give the same limits.
The explanation (`rationale`) is a fixed template filled with the computed
values. If the team later adds a model-written explanation, it may only
restate numbers this module returned.

## Step 1: two scores

Each answer gives 0, 1 or 2 points.

**Willingness** (is the investor willing to take risk?)

| Answer | 0 | 1 | 2 |
|---|---|---|---|
| Risk tolerance | low | medium | high |
| Reaction to a 20% loss | sell all | sell some | hold, buy more |
| Investment goal | capital preservation | income, balanced growth | capital growth |

**Capacity** (can the investor afford to take risk?)

| Answer | 0 | 1 | 2 |
|---|---|---|---|
| Time horizon | short | medium | long |
| Liquidity need | high | medium | low |
| Maximum acceptable loss | under 10% | 10% to under 25% | 25% or more |

## Step 2: the level

Each score (0 to 6) maps to a level: 0-2 conservative, 3-4 moderate, 5-6
aggressive. The investor gets the **lower** of the two levels, so someone
willing to take risk but unable to bear losses is not placed in an
aggressive portfolio. A beginner is held at moderate at most.

## Step 3: the limits

| Level | Max in shares | Min in cash | Max per company | Max per sector |
|---|---|---|---|---|
| conservative | 30% | 70% | 5% | 15% |
| moderate | 60% | 40% | 10% | 25% |
| aggressive | 85% | 15% | 15% | 35% |

The universe is PSX shares plus CASH, so cash is whatever is not in shares
and `min_liquidity_pct = 100 - max_equity_pct`. The moderate row matches
the fixed-rule baseline (60% shares, 40% cash). All rows are feasible for
`psx_v1` (6 sectors, 3 companies each).

## Behavioural flags

Reported in `behavioral_flags`, always in this order:

| Flag | Raised when |
|---|---|
| `panic_selling_risk` | would sell everything after a 20% fall |
| `inexperienced_investor` | experience is beginner |
| `experience_cap_applied` | a beginner's level was lowered to moderate |
| `appetite_exceeds_capacity` | willingness level is above capacity level |
| `inconsistent_loss_answers` | high tolerance but loss limit under 10%, or low tolerance but 25% or more |
| `short_horizon_growth_goal` | short horizon with a capital-growth goal |
| `high_liquidity_need` | liquidity need is high |

The last two conflicts (`inconsistent_loss_answers`,
`appetite_exceeds_capacity`) also add a warning asking for the answers to be
confirmed.

## What the Risk Profiler does not use

`portfolio_mode`, `investable_capital_pkr` and `existing_holdings` go to
deterministic quant (`PortfolioBuildContext`, ADR-0006, Proposed). They never
appear in the constraints or the rationale; a test checks this.

## Spread over all answers

Over all 3,888 combinations of answers (loss limits 5%, 15% and 30%):
conservative 55%, moderate 43%, aggressive 2%. Aggressive needs high scores
on both willingness and capacity. This is a deliberate lean towards caution;
the thresholds and limits are design choices to justify in the thesis and
may be tuned (change `RULES_VERSION` when they are).

## Tests

- `tests/agents/test_risk_profiler.py`:
  - every combination of answers gives valid constraints;
  - the same answers give the same output;
  - moving any one answer a step safer never raises the level or the share
    limit and never lowers cash (RQ3 monotonicity);
  - capital and holdings never reach the output.
- `tests/isolation/test_profile_isolation.py` (Rule 1, never skipped): only
  the Risk Profiler and onboarding may import the questionnaire models.
