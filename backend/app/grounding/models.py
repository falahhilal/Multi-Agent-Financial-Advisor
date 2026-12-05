"""Frozen record types for the grounding layer (Rule 2, FR-06).

Every model is immutable (``frozen=True``) and rejects undeclared fields.
Sequences are tuples so a record cannot be mutated through a list it holds.
Text fields are *not* whitespace-stripped: claim offsets index into the
original agent text.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

EnforcementMode = Literal["block", "log_only"]
ENFORCEMENT_MODES: tuple[EnforcementMode, ...] = ("block", "log_only")

ClaimKind = Literal["numeric", "attributed", "qualitative"]
HARD_BLOCK_KINDS: frozenset[ClaimKind] = frozenset({"numeric", "attributed"})

Verdict = Literal["matched", "unmatched", "flagged_qualitative"]

# The kind/verdict pairs that can occur, in report order. Qualitative claims
# are never verified, so they are only ever "flagged_qualitative"; hard kinds
# are only ever "matched" or "unmatched".
KIND_VERDICT_PAIRS: tuple[tuple[ClaimKind, Verdict], ...] = (
    ("numeric", "matched"),
    ("numeric", "unmatched"),
    ("attributed", "matched"),
    ("attributed", "unmatched"),
    ("qualitative", "flagged_qualitative"),
)

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
RawText = Annotated[str, StringConstraints(min_length=1)]
DebateRound = Annotated[int, Field(ge=1, le=3)]


class GroundingModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AgentText(GroundingModel):
    """One block of agent prose to enforce, with the passages it cites.

    ``round`` is the debate round (1-3), or None outside the debate.
    ``field_path`` locates the text in the agent's output, for example
    ``key_findings[0].explanation``. ``source_citation_ids`` is provenance
    only; matching uses ``cited_passage_ids``.
    """

    agent: Label
    round: DebateRound | None = None
    field_path: Label
    text: RawText
    cited_passage_ids: tuple[Label, ...] = ()
    source_citation_ids: tuple[Label, ...] = ()


class Claim(GroundingModel):
    """One sentence-level claim extracted from an AgentText."""

    claim_id: Label
    agent: Label
    round: DebateRound | None
    field_path: Label
    sentence_index: Annotated[int, Field(ge=0)]
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]
    text: RawText
    kind: ClaimKind
    numbers: tuple[str, ...]
    source_cues: tuple[str, ...]
    cited_passage_ids: tuple[str, ...]
    source_citation_ids: tuple[str, ...]


class ClaimVerdict(GroundingModel):
    verdict: Verdict
    reason: Label
    supporting_passage_ids: tuple[str, ...] = ()
    unresolved_cited_ids: tuple[str, ...] = ()


class ClaimRecord(GroundingModel):
    """One registry row: the claim, its verdict, and the enforcement outcome.

    ``blocked`` is True for a hard-kind claim with verdict ``unmatched``. It
    is identical in both modes: in ``block`` mode the sentence is removed
    from the visible text; in ``log_only`` it is a would-be block, logged the
    same way, and the text is left untouched.
    """

    claim: Claim
    verdict: ClaimVerdict
    blocked: bool
    mode: EnforcementMode
    model_version: Label
    timestamp: AwareDatetime


class PassageIdViolation(GroundingModel):
    """A cited passage id that does not resolve against the run's passages."""

    agent: Label
    round: DebateRound | None
    field_path: Label
    passage_id: Label
    reason: Label
    mode: EnforcementMode
    model_version: Label
    timestamp: AwareDatetime


class KindVerdictCount(GroundingModel):
    kind: ClaimKind
    verdict: Verdict
    count: Annotated[int, Field(ge=0)]


class EnforcementReport(GroundingModel):
    """Per-run summary for run metadata.

    ``blocked_count`` counts claims the policy blocks. In ``log_only`` mode
    they are would-be blocks: same count, text not removed.
    """

    mode: EnforcementMode
    model_version: Label
    generated_at: AwareDatetime
    total_texts: Annotated[int, Field(ge=0)]
    total_claims: Annotated[int, Field(ge=0)]
    counts: tuple[KindVerdictCount, ...]
    blocked_count: Annotated[int, Field(ge=0)]
    flagged_count: Annotated[int, Field(ge=0)]
    unresolved_passage_id_count: Annotated[int, Field(ge=0)]


class EnforcedText(GroundingModel):
    """Enforcement outcome for one AgentText.

    ``visible_text`` is what may reach the user: in ``block`` mode the
    original with blocked sentences cut out (None when nothing is left); in
    ``log_only`` mode the original, unchanged.
    """

    agent: Label
    round: DebateRound | None
    field_path: Label
    original_text: RawText
    claim_ids: tuple[str, ...]
    blocked_claim_ids: tuple[str, ...]
    visible_text: str | None


class EnforcementResult(GroundingModel):
    texts: tuple[EnforcedText, ...]
    records: tuple[ClaimRecord, ...]
    violations: tuple[PassageIdViolation, ...]
    report: EnforcementReport
