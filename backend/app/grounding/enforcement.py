"""Claim enforcement: extract, verify, record, and (in ``block`` mode) remove.

Policy (CLAUDE.md Rule 2):

* Numeric and attributed claims that are ``unmatched`` are blocked.
  Qualitative claims are flagged and logged, never blocked.
* ``block`` mode removes blocked sentences from the visible text.
  ``log_only`` mode (the ablation, Rule 4) removes nothing; every verdict and
  every would-be block is recorded and logged exactly as in ``block`` mode.
* Every extracted claim gets a registry record, blocked or not, so nothing
  is silently dropped. Blocks and unresolved passage ids are also emitted on
  the ``app.grounding.enforcement`` logger at WARNING.
* Verification happens once per claim. There is no retry and no fallback
  matcher.

The mode comes from ``ENFORCEMENT_MODE`` via ``enforcement_mode_from_env``
only; ``enforce`` takes it as an explicit argument and records it.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from datetime import datetime

from app.schemas.common import RetrievedPassage
from app.schemas.macro import MacroAgentInput, MacroAgentOutput

from .claim_extractor import extract_claims
from .models import (
    ENFORCEMENT_MODES,
    HARD_BLOCK_KINDS,
    KIND_VERDICT_PAIRS,
    AgentText,
    ClaimRecord,
    EnforcedText,
    EnforcementMode,
    EnforcementReport,
    EnforcementResult,
    KindVerdictCount,
    PassageIdViolation,
)
from .registry import ClaimRegistry
from .verifier import index_passages, verify_claim

logger = logging.getLogger(__name__)

ENV_VAR = "ENFORCEMENT_MODE"
DEFAULT_MODE: EnforcementMode = "block"


def enforcement_mode_from_env(environ: Mapping[str, str] | None = None) -> EnforcementMode:
    """Read ``ENFORCEMENT_MODE``. Unset means ``block``. The value must be
    exactly ``block`` or ``log_only`` (no case folding, no trimming);
    anything else, including an empty string, raises ValueError."""
    env = os.environ if environ is None else environ
    if ENV_VAR not in env:
        return DEFAULT_MODE
    value = env[ENV_VAR]
    if value == "block":
        return "block"
    if value == "log_only":
        return "log_only"
    raise ValueError(
        f"{ENV_VAR} must be one of {ENFORCEMENT_MODES}, got {value!r}"
    )


def texts_from_macro_output(
    output: MacroAgentOutput, round: int | None = None
) -> list[AgentText]:
    """Every MacroFinding.finding and .explanation as an AgentText citing
    that finding's passage_ids and source_citation_ids."""
    texts: list[AgentText] = []
    for i, finding in enumerate(output.key_findings):
        for field in ("finding", "explanation"):
            texts.append(
                AgentText(
                    agent="macro",
                    round=round,
                    field_path=f"key_findings[{i}].{field}",
                    text=getattr(finding, field),
                    cited_passage_ids=tuple(finding.passage_ids),
                    source_citation_ids=tuple(finding.source_citation_ids),
                )
            )
    return texts


def unresolved_passage_ids(
    texts: Sequence[AgentText], passages: Sequence[RetrievedPassage]
) -> list[tuple[AgentText, str]]:
    """(text, passage_id) for every cited id absent from the run's passages,
    in input order, each id once per text."""
    known = set(index_passages(passages))
    found: list[tuple[AgentText, str]] = []
    for item in texts:
        for pid in dict.fromkeys(item.cited_passage_ids):
            if pid not in known:
                found.append((item, pid))
    return found


def check_macro_passage_ids(
    output: MacroAgentOutput, macro_input: MacroAgentInput
) -> list[str]:
    """docs/agent-contracts.md: MacroFinding.passage_ids must resolve against
    the retrieved passages in MacroAgentInput. Returns the unresolved ids as
    ``key_findings[i]: <id>``; empty means every id resolves."""
    pairs = unresolved_passage_ids(
        [t for t in texts_from_macro_output(output) if t.field_path.endswith(".finding")],
        macro_input.retrieved_passages,
    )
    return [f"{t.field_path.rsplit('.', 1)[0]}: {pid}" for t, pid in pairs]


def _visible_text(text: str, removed_spans: list[tuple[int, int]]) -> str | None:
    if not removed_spans:
        return text
    parts: list[str] = []
    cursor = 0
    for start, end in sorted(removed_spans):
        parts.append(text[cursor:start])
        cursor = end
        while cursor < len(text) and text[cursor] in " \t":
            cursor += 1
    parts.append(text[cursor:])
    visible = "".join(parts).strip()
    return visible or None


def enforce(
    texts: Sequence[AgentText],
    passages: Sequence[RetrievedPassage],
    mode: EnforcementMode,
    model_version: str,
    now: datetime,
    registry: ClaimRegistry,
) -> EnforcementResult:
    if mode not in ENFORCEMENT_MODES:
        raise ValueError(f"mode must be one of {ENFORCEMENT_MODES}, got {mode!r}")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not model_version or not model_version.strip():
        raise ValueError("model_version must be a non-empty string")
    keys = [(t.agent, t.round, t.field_path) for t in texts]
    if len(keys) != len(set(keys)):
        raise ValueError("each AgentText needs a unique (agent, round, field_path)")
    index_passages(passages)  # rejects conflicting duplicate ids up front

    violations: list[PassageIdViolation] = []
    for item, pid in unresolved_passage_ids(texts, passages):
        violation = PassageIdViolation(
            agent=item.agent,
            round=item.round,
            field_path=item.field_path,
            passage_id=pid,
            reason="cited passage id does not resolve against this run's passages",
            mode=mode,
            model_version=model_version,
            timestamp=now,
        )
        registry.append_violation(violation)
        violations.append(violation)
        logger.warning("grounding.passage_id_violation %s", violation.model_dump_json())

    enforced: list[EnforcedText] = []
    records: list[ClaimRecord] = []
    for item in texts:
        removed: list[tuple[int, int]] = []
        blocked_ids: list[str] = []
        claim_ids: list[str] = []
        for claim in extract_claims(item):
            verdict = verify_claim(claim, passages)
            blocked = claim.kind in HARD_BLOCK_KINDS and verdict.verdict == "unmatched"
            record = ClaimRecord(
                claim=claim,
                verdict=verdict,
                blocked=blocked,
                mode=mode,
                model_version=model_version,
                timestamp=now,
            )
            registry.append(record)
            records.append(record)
            claim_ids.append(claim.claim_id)
            if blocked:
                blocked_ids.append(claim.claim_id)
                removed.append((claim.start, claim.end))
                logger.warning("grounding.blocked %s", record.model_dump_json())
            elif verdict.verdict == "flagged_qualitative":
                logger.info("grounding.flagged %s", record.model_dump_json())
        enforced.append(
            EnforcedText(
                agent=item.agent,
                round=item.round,
                field_path=item.field_path,
                original_text=item.text,
                claim_ids=tuple(claim_ids),
                blocked_claim_ids=tuple(blocked_ids),
                visible_text=(
                    _visible_text(item.text, removed) if mode == "block" else item.text
                ),
            )
        )

    counts = tuple(
        KindVerdictCount(
            kind=kind,
            verdict=verdict_label,
            count=sum(
                1 for r in records
                if r.claim.kind == kind and r.verdict.verdict == verdict_label
            ),
        )
        for kind, verdict_label in KIND_VERDICT_PAIRS
    )
    report = EnforcementReport(
        mode=mode,
        model_version=model_version,
        generated_at=now,
        total_texts=len(texts),
        total_claims=len(records),
        counts=counts,
        blocked_count=sum(1 for r in records if r.blocked),
        flagged_count=sum(1 for r in records if r.verdict.verdict == "flagged_qualitative"),
        unresolved_passage_id_count=len(violations),
    )
    return EnforcementResult(
        texts=tuple(enforced),
        records=tuple(records),
        violations=tuple(violations),
        report=report,
    )
