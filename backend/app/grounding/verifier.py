"""Pure claim verification against one run's retrieved passages.

Matching rule (v1, lexical, no fuzzy widening, no synonyms, no semantics):

* Qualitative claims are not verified. Verdict ``flagged_qualitative``.
* A hard-kind claim (numeric or attributed) is ``matched`` only if all of:

  1. it cites at least one passage id, and at least one cited id exists
     among the passages passed in (the run's passages, nothing else);
  2. numeric: every normalised number in the claim (see
     ``claim_extractor``) is one of the normalised number tokens of at least
     one resolved cited passage. Different numbers may be found in different
     cited passages. Comparison is exact string equality after
     normalisation, so ``6.0`` == ``6`` and ``6%`` == ``6``, but ``6.1`` !=
     ``6`` and ``1.5`` derived from ``5.6 - 4.1`` is not found;
  3. every source cue the claim relies on (attributed claims, and numeric
     claims that also carry an attribution) occurs as a whole word or phrase
     in at least one resolved cited passage: case-sensitively for an all-caps
     acronym, case-insensitively otherwise. ``SBP`` does not match ``State
     Bank of Pakistan``.

  Otherwise the verdict is ``unmatched`` and the reason names the first
  failing condition and what was missing. Unresolved cited ids are reported
  on the verdict either way.

What this rule cannot see: a number or source that is present in the
passage but used with a different meaning, direction or subject (for
example ``4.1`` quoted for the wrong series, or "the review was delayed"
against a passage saying it was completed) is matched. That is a known false
negative of v1, measured in the labelled fixture.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.schemas.common import RetrievedPassage

from .claim_extractor import cue_pattern, extract_numbers
from .models import Claim, ClaimVerdict


def index_passages(passages: Sequence[RetrievedPassage]) -> dict[str, RetrievedPassage]:
    """Map passage id to passage. Duplicate ids with different text are
    ambiguous evidence and raise; exact duplicates collapse."""
    index: dict[str, RetrievedPassage] = {}
    for passage in passages:
        existing = index.get(passage.passage_id)
        if existing is not None and existing != passage:
            raise ValueError(f"conflicting passages share id {passage.passage_id!r}")
        index[passage.passage_id] = passage
    return index


def verify_claim(claim: Claim, passages: Sequence[RetrievedPassage]) -> ClaimVerdict:
    index = index_passages(passages)
    cited = tuple(dict.fromkeys(claim.cited_passage_ids))
    resolved = tuple(pid for pid in cited if pid in index)
    unresolved = tuple(pid for pid in cited if pid not in index)

    if claim.kind == "qualitative":
        return ClaimVerdict(
            verdict="flagged_qualitative",
            reason="qualitative claim: logged and flagged, not verified",
            supporting_passage_ids=resolved,
            unresolved_cited_ids=unresolved,
        )

    def unmatched(reason: str) -> ClaimVerdict:
        return ClaimVerdict(
            verdict="unmatched", reason=reason, unresolved_cited_ids=unresolved
        )

    if not cited:
        return unmatched("no passage cited")
    if not resolved:
        return unmatched(
            "no cited passage id exists in this run's passages: " + ", ".join(cited)
        )

    support: dict[str, None] = {}

    if claim.numbers:
        passage_numbers = {pid: set(extract_numbers(index[pid].text)) for pid in resolved}
        missing = []
        for number in claim.numbers:
            hits = [pid for pid in resolved if number in passage_numbers[pid]]
            if hits:
                support.setdefault(hits[0], None)
            else:
                missing.append(number)
        if missing:
            return unmatched(
                "numbers not found in cited passages: " + ", ".join(missing)
            )

    if claim.source_cues:
        missing = []
        for cue in claim.source_cues:
            pattern = cue_pattern(cue)
            hits = [pid for pid in resolved if pattern.search(index[pid].text)]
            if hits:
                support.setdefault(hits[0], None)
            else:
                missing.append(cue)
        if missing:
            return unmatched(
                "source cues not found in cited passages: " + ", ".join(missing)
            )

    if not support:  # pragma: no cover - a hard kind always has numbers or cues
        return unmatched("claim has neither numbers nor source cues to verify")

    return ClaimVerdict(
        verdict="matched",
        reason="all numbers and source cues found in cited passages",
        supporting_passage_ids=tuple(support),
        unresolved_cited_ids=unresolved,
    )
