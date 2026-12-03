# Session 2026-12-03 — Debate output for quant's tie-breaker

**Who:** Maryam Asif

Previous worklog: [2026-11-30-maryam-debate-orchestration.md](2026-11-30-maryam-debate-orchestration.md).
Mahrukh, starting `quant/` on `feat/quant-core`, asked for both sides'
final positions on each unresolved proposition; quant only got a `neutral`
placeholder.

## Decisions taken

1. **The Debate output lists every unresolved proposition with both sides'
   final positions** (Maryam, at Mahrukh's request). New `unresolved` list:
   topic (a sector or `overall`), and for Macro and Sector the final stance,
   confidence and source IDs. This also covers an unresolved overall view,
   which the contract could not express before.
2. **Kept for compatibility** (Maryam): the placeholders in the market view
   and `unresolved_sectors`; the schema checks that `unresolved_sectors` and
   `unresolved` name the same sectors.

## Work done

All by Maryam, on `maryam/debate-unresolved`:

- `backend/app/schemas/debate.py`: `SidePosition`, `UnresolvedProposition`
  (stances must fit the topic and differ), `DebateOutput.unresolved`
  (optional, default empty) with checks.
- `backend/app/agents/debate.py`: fills `unresolved` from round-3 positions
  (a side with no valid round-3 argument keeps its original view).
- `docs/agent-contracts.md` updated (Rule 5).
- Tests: 4 added or extended in `tests/agents/test_debate_agent.py`.
  `pytest tests` from `backend/`: 832 passed, 1 skipped
  (`test_macro_sbp_documents.py`, needs local SBP files), 8 failed (the
  Sector Agent tests that fail on `main` too). ruff, black, mypy `--strict`
  clean on the changed files.

## Still open

- Mahrukh's tie-break questions (which side wins; whether it depends on
  the investor's risk level) are hers to decide; Maryam's answers sent.
