"""Grounding layer (plan Step 5, CLAUDE.md Rule 2).

Extracts sentence-level claims from agent text, verifies them against the
run's retrieved passages, records every verdict in an append-only registry,
and blocks unmatched numeric and attributed claims in ``block`` mode.

This package must not import agents, orchestration, quant, retrieval, any
LLM client, or any investor schema; ``app.quant`` must not import it.
"""

from .claim_extractor import (
    extract_claims,
    extract_numbers,
    normalise_number,
    split_sentences,
)
from .enforcement import (
    check_macro_passage_ids,
    enforce,
    enforcement_mode_from_env,
    texts_from_macro_output,
    unresolved_passage_ids,
)
from .models import (
    AgentText,
    Claim,
    ClaimKind,
    ClaimRecord,
    ClaimVerdict,
    EnforcedText,
    EnforcementMode,
    EnforcementReport,
    EnforcementResult,
    KindVerdictCount,
    PassageIdViolation,
    Verdict,
)
from .registry import ClaimRegistry
from .verifier import verify_claim

__all__ = [
    "AgentText",
    "Claim",
    "ClaimKind",
    "ClaimRecord",
    "ClaimRegistry",
    "ClaimVerdict",
    "EnforcedText",
    "EnforcementMode",
    "EnforcementReport",
    "EnforcementResult",
    "KindVerdictCount",
    "PassageIdViolation",
    "Verdict",
    "check_macro_passage_ids",
    "enforce",
    "enforcement_mode_from_env",
    "extract_claims",
    "extract_numbers",
    "normalise_number",
    "split_sentences",
    "texts_from_macro_output",
    "unresolved_passage_ids",
    "verify_claim",
]
