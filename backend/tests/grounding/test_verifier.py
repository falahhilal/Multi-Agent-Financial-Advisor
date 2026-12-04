from __future__ import annotations

import pytest

from app.grounding import AgentText, extract_claims, verify_claim
from app.schemas.common import RetrievedPassage

P = [
    RetrievedPassage(passage_id="p-rate", source_citation_id="s1",
                     text="The MPC kept the policy rate at 6 percent in March 2026."),
    RetrievedPassage(passage_id="p-cpi", source_citation_id="s2",
                     text="The statement says CPI inflation was 6.0% and food inflation 7.25%."),
]


def _verdict(text: str, cited: tuple[str, ...]):  # type: ignore[no-untyped-def]
    (claim,) = extract_claims(AgentText(agent="macro", field_path="f", text=text,
                                        cited_passage_ids=cited))
    return claim, verify_claim(claim, P)


@pytest.mark.parametrize(
    ("text", "cited"),
    [
        ("The rate is 6.0 percent.", ("p-rate",)),     # 6.0 vs 6
        ("CPI inflation was 6 percent.", ("p-cpi",)),  # 6 vs 6.0%
        ("CPI inflation was 6%.", ("p-cpi",)),         # 6% vs 6.0%
        ("Food inflation was 7.250%.", ("p-cpi",)),
        ("The rate was 6% in March 2026.", ("p-rate", "p-cpi")),
        ("The rate was 6% while food inflation was 7.25%.", ("p-rate", "p-cpi")),
    ],
)
def test_numeric_matched(text: str, cited: tuple[str, ...]) -> None:
    claim, v = _verdict(text, cited)
    assert claim.kind == "numeric"
    assert v.verdict == "matched", v.reason


@pytest.mark.parametrize(
    ("text", "cited", "reason_part"),
    [
        ("The rate is 6.5 percent.", ("p-rate",), "6.5"),
        ("The rate is 60 percent.", ("p-rate",), "60"),
        ("The rate is 6 percent.", (), "no passage cited"),
        ("The rate is 6 percent.", ("ghost",), "no cited passage id exists"),
        ("Food inflation was 7.25%.", ("p-rate",), "7.25"),  # number only in an uncited passage
    ],
)
def test_numeric_unmatched(text: str, cited: tuple[str, ...], reason_part: str) -> None:
    _, v = _verdict(text, cited)
    assert v.verdict == "unmatched"
    assert reason_part in v.reason


def test_numeric_with_cue_needs_cue_too() -> None:
    _, ok = _verdict("The MPC kept the rate at 6 percent.", ("p-rate",))
    _, bad = _verdict("The SBP kept the rate at 6 percent.", ("p-rate",))
    assert ok.verdict == "matched"
    assert bad.verdict == "unmatched" and "SBP" in bad.reason


def test_attributed_matched_and_unmatched() -> None:
    claim, ok = _verdict("The statement says inflation eased.", ("p-cpi",))
    assert claim.kind == "attributed" and ok.verdict == "matched"
    _, wrong_passage = _verdict("The statement says inflation eased.", ("p-rate",))
    assert wrong_passage.verdict == "unmatched" and "statement" in wrong_passage.reason
    _, no_synonym = _verdict("The State Bank kept rates on hold.", ("p-rate",))
    assert no_synonym.verdict == "unmatched"
    _, uncited = _verdict("The MPC kept rates on hold.", ())
    assert uncited.verdict == "unmatched"


def test_partially_resolved_citations_still_match_and_report_ghosts() -> None:
    _, v = _verdict("The rate is 6 percent.", ("ghost", "p-rate"))
    assert v.verdict == "matched"
    assert v.unresolved_cited_ids == ("ghost",)
    assert v.supporting_passage_ids == ("p-rate",)


def test_qualitative_is_flagged_not_verified() -> None:
    claim, v = _verdict("Easing may help equities.", ())
    assert claim.kind == "qualitative"
    assert v.verdict == "flagged_qualitative"


def test_conflicting_duplicate_passage_ids_raise() -> None:
    (claim,) = extract_claims(AgentText(agent="m", field_path="f", text="x is 6.",
                                        cited_passage_ids=("p",)))
    dupes = [RetrievedPassage(passage_id="p", source_citation_id="s", text="6"),
             RetrievedPassage(passage_id="p", source_citation_id="s", text="7")]
    with pytest.raises(ValueError, match="conflicting"):
        verify_claim(claim, dupes)
