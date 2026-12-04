from __future__ import annotations

import pytest

from app.grounding import (
    AgentText,
    extract_claims,
    extract_numbers,
    normalise_number,
    split_sentences,
)
from app.grounding.claim_extractor import classify


@pytest.mark.parametrize(
    ("token", "expected"),
    [("6", "6"), ("6.0", "6"), ("6.00", "6"), ("06", "6"), ("1,234.50", "1234.5"),
     ("118,450", "118450"), ("100", "100"), ("0.30", "0.3"), ("6%", "6")],
)
def test_normalise_number(token: str, expected: str) -> None:
    assert normalise_number(token) == expected


def test_extract_numbers_strips_percent_commas_and_dedupes() -> None:
    assert extract_numbers("Rate 6% then 6.0 percent, index 118,450 (FY27).") == (
        "6", "118450", "27",
    )


def test_sentence_split_keeps_decimals_and_abbreviations() -> None:
    text = "Rates were 11.5% in the U.S. economy, e.g. for banks. Rs. 5 is small!\nNext line"
    assert [s.text for s in split_sentences(text)] == [
        "Rates were 11.5% in the U.S. economy, e.g. for banks.",
        "Rs. 5 is small!",
        "Next line",
    ]


def test_sentence_offsets_index_the_original_text() -> None:
    text = "  First one.   Second one.  "
    for s in split_sentences(text):
        assert text[s.start:s.end] == s.text


@pytest.mark.parametrize(
    ("sentence", "kind", "cues"),
    [
        ("Inflation eased to 4.1% in October.", "numeric", ()),
        ("The SBP held the rate at 11 percent.", "numeric", ("SBP",)),
        ("The SBP raised the policy rate.", "attributed", ("SBP",)),
        ("The statement says inflation is easing.", "attributed", ("statement",)),
        ("The minutes note upside risks.", "attributed", ("minutes",)),
        ("According to the State Bank of Pakistan, risks remain.", "attributed",
         ("State Bank of Pakistan",)),
        ("According to analysts at a brokerage, demand is firm.", "attributed",
         ("analysts at a brokerage",)),
        ("Lower inflation may support equities.", "qualitative", ()),
        ("Exporters remain sensitive to SBP policy.", "qualitative", ()),
        ("The policy rate was cut to twelve percent.", "qualitative", ()),
    ],
)
def test_each_claim_kind_is_classified(sentence: str, kind: str, cues: tuple[str, ...]) -> None:
    got_kind, _, got_cues = classify(sentence)
    assert got_kind == kind
    assert got_cues == cues


def test_acronym_cues_are_case_sensitive() -> None:
    # "imf" in lower case is not the IMF acronym; no source term, no attribution.
    assert classify("The imf said nothing.")[0] == "qualitative"


def test_extract_claims_one_per_sentence_with_stable_ids() -> None:
    item = AgentText(agent="macro", round=2, field_path="x", text="A is 1. B said so.",
                     cited_passage_ids=("p1",))
    claims = extract_claims(item)
    assert [c.claim_id for c in claims] == ["macro|r2|x|s0", "macro|r2|x|s1"]
    assert [c.kind for c in claims] == ["numeric", "qualitative"]
    assert all(c.cited_passage_ids == ("p1",) for c in claims)
