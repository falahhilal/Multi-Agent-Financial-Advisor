"""Deterministic, sentence-level claim extraction. No LLM, no network.

Rules, applied in this order:

1. Sentence splitting. A sentence ends at a newline, or at a run of
   ``.``, ``!`` or ``?`` (optionally followed by closing quotes or brackets)
   that is followed by whitespace. That boundary is ignored when the token
   ending at it is a listed abbreviation (``ABBREVIATIONS``, case-insensitive)
   or a run of single-letter initials such as ``U.S.``. A decimal point is
   never a boundary because it is not followed by whitespace. Empty segments
   are discarded. Each sentence is one claim: there is no sub-sentence
   decomposition in v1, so a sentence with two facts stands or falls whole.

2. Numbers. A number token is ``\\d{1,3}(,\\d{3})+(\\.\\d+)?`` or
   ``\\d+(\\.\\d+)?``, wherever it occurs, including inside identifiers
   (``FY27`` gives 27, ``KSE-100`` gives 100, ``Rs10bn`` gives 10). Signs are
   not part of the token. Normalisation strips commas, parses the token as a
   decimal and prints it without exponent or trailing zeros: ``6.0`` -> ``6``,
   ``1,234.50`` -> ``1234.5``, ``03`` -> ``3``. A trailing ``%`` is not part of
   the token, so ``6%`` and ``6`` normalise alike. Numbers written as words
   (``twelve percent``) are not detected. A date such as ``2026-03-15``
   yields the numbers 2026, 3 and 15.

3. Attribution. A sentence is attributed when either
   (a) it contains ``according to`` (case-insensitive), or
   (b) it contains a listed source term (``SOURCE_TERMS``) and a listed
       reporting or action verb (``REPORTING_VERBS``, exact inflected forms,
       case-insensitive, whole word).
   The cues it relies on are every listed source term found in the sentence
   (longest match first, non-overlapping; acronyms match case-sensitively,
   other terms case-insensitively), plus, for ``according to``, the phrase
   after it (leading ``the`` dropped, up to the first comma, full stop,
   semicolon, `` that `` or six words) when that phrase contains no listed
   source term.

4. Kind. ``numeric`` if the sentence has at least one number token;
   otherwise ``attributed`` if rule 3 holds; otherwise ``qualitative``.
   A numeric sentence that also satisfies rule 3 keeps its cues, and the
   verifier checks them in addition to its numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .models import AgentText, Claim, ClaimKind

ABBREVIATIONS: frozenset[str] = frozenset(
    {"e.g.", "i.e.", "vs.", "rs.", "no.", "mr.", "ms.", "dr.", "approx.",
     "inc.", "ltd.", "co.", "corp.", "st."}
)

# Acronyms (all upper case) match case-sensitively; the rest case-insensitively.
SOURCE_TERMS: tuple[str, ...] = (
    # institutions
    "State Bank of Pakistan", "State Bank", "SBP",
    "Monetary Policy Committee", "MPC",
    "Pakistan Bureau of Statistics", "PBS",
    "Ministry of Finance", "Finance Ministry",
    "Pakistan Stock Exchange", "PSX", "SECP",
    "IMF", "International Monetary Fund", "World Bank",
    "Asian Development Bank", "ADB", "Federal Reserve", "FRED",
    "NEPRA", "OGRA",
    # issuers and generic sources
    "company", "management", "government",
    # documents
    "monetary policy statement", "statement", "minutes", "filing", "report",
    "press release", "release", "bulletin", "survey", "announcement",
    "circular", "notification",
)

REPORTING_VERBS: frozenset[str] = frozenset(
    {
        "say", "says", "said", "states", "stated", "note", "notes", "noted",
        "reports", "reported", "announce", "announces", "announced",
        "raise", "raises", "raised", "cut", "cuts", "kept", "keep", "keeps",
        "held", "holds", "lowered", "lowers", "increased", "increases",
        "decreased", "decreases", "maintained", "maintains", "show", "shows",
        "showed", "indicate", "indicates", "indicated", "reveal", "reveals",
        "revealed", "confirm", "confirms", "confirmed", "project", "projects",
        "projected", "estimate", "estimates", "estimated", "expects",
        "expected", "forecast", "forecasts", "warn", "warns", "warned",
        "highlight", "highlights", "highlighted", "observe", "observes",
        "observed", "decide", "decides", "decided", "left", "publish",
        "publishes", "published", "reiterated", "signalled", "signaled",
    }
)

_BOUNDARY = re.compile(r"[.!?]+[\"')\]]*(?=\s)|\n")
_INITIALS = re.compile(r"(?:[A-Za-z]\.)+")
NUMBER_PATTERN = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_ACCORDING_TO = re.compile(r"\baccording to\s+", re.IGNORECASE)
_PHRASE_END = re.compile(r"[,.;]|\sthat\s", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True)
class Sentence:
    index: int
    start: int
    end: int
    text: str


def split_sentences(text: str) -> list[Sentence]:
    pieces: list[tuple[int, int]] = []
    start = 0
    for match in _BOUNDARY.finditer(text):
        end = match.end()
        if match.group() != "\n":
            before = text[start:end].split()
            token = before[-1].rstrip("\"')]") if before else ""
            if token.lower() in ABBREVIATIONS or _INITIALS.fullmatch(token):
                continue
        pieces.append((start, end))
        start = end
    pieces.append((start, len(text)))

    sentences: list[Sentence] = []
    for raw_start, raw_end in pieces:
        segment = text[raw_start:raw_end]
        stripped = segment.strip()
        if not stripped:
            continue
        lead = len(segment) - len(segment.lstrip())
        s = raw_start + lead
        sentences.append(Sentence(len(sentences), s, s + len(stripped), stripped))
    return sentences


def normalise_number(token: str) -> str:
    cleaned = token.replace(",", "").rstrip("%")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:  # pragma: no cover - regex guarantees digits
        raise ValueError(f"not a number: {token!r}") from exc
    text = format(value.normalize(), "f")
    return text if text != "-0" else "0"


def extract_numbers(text: str) -> tuple[str, ...]:
    """Normalised number tokens in order of first appearance, deduplicated."""
    seen: dict[str, None] = {}
    for match in NUMBER_PATTERN.finditer(text):
        seen.setdefault(normalise_number(match.group()), None)
    return tuple(seen)


def _term_pattern(term: str) -> re.Pattern[str]:
    flags = 0 if term.isupper() else re.IGNORECASE
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", flags)


_TERM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (term, _term_pattern(term))
    for term in sorted(SOURCE_TERMS, key=lambda t: (-len(t), t))
)


def cue_pattern(cue: str) -> re.Pattern[str]:
    """How a cue is looked up in passage text: whole word or phrase,
    case-sensitive for an all-caps acronym, case-insensitive otherwise."""
    return _term_pattern(cue)


def find_source_terms(text: str) -> list[tuple[int, str]]:
    """Listed source terms in ``text`` as (offset, term), longest match first,
    non-overlapping, sorted by offset."""
    taken: list[tuple[int, int]] = []
    found: list[tuple[int, str]] = []
    for term, pattern in _TERM_PATTERNS:
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((m.start(), term))
    return sorted(found)


def _according_to_phrase(text: str) -> str | None:
    match = _ACCORDING_TO.search(text)
    if match is None:
        return None
    rest = text[match.end():]
    stop = _PHRASE_END.search(rest)
    phrase_words = (rest[: stop.start()] if stop else rest).split()[:6]
    if phrase_words and phrase_words[0].lower() == "the":
        phrase_words = phrase_words[1:]
    phrase = " ".join(phrase_words).strip("\"'()[]")
    return phrase or None


def attribution_cues(text: str) -> tuple[str, ...] | None:
    """The cues an attributed sentence relies on, or None if not attributed."""
    terms = find_source_terms(text)
    has_according_to = _ACCORDING_TO.search(text) is not None
    words = {w.lower() for w in _WORD.findall(text)}
    has_verb = bool(words & REPORTING_VERBS)
    if not has_according_to and not (terms and has_verb):
        return None
    cues: dict[str, None] = {}
    for _, term in terms:
        cues.setdefault(term, None)
    if has_according_to:
        phrase = _according_to_phrase(text)
        if phrase is not None and not find_source_terms(phrase):
            cues.setdefault(phrase, None)
    return tuple(cues)


def classify(text: str) -> tuple[ClaimKind, tuple[str, ...], tuple[str, ...]]:
    """Return (kind, numbers, source_cues) for one sentence."""
    numbers = extract_numbers(text)
    cues = attribution_cues(text)
    if numbers:
        return "numeric", numbers, cues or ()
    if cues is not None:
        return "attributed", (), cues
    return "qualitative", (), ()


def claim_id_for(item: AgentText, sentence_index: int) -> str:
    round_part = "-" if item.round is None else str(item.round)
    return f"{item.agent}|r{round_part}|{item.field_path}|s{sentence_index}"


def extract_claims(item: AgentText) -> list[Claim]:
    claims: list[Claim] = []
    for sentence in split_sentences(item.text):
        kind, numbers, cues = classify(sentence.text)
        claims.append(
            Claim(
                claim_id=claim_id_for(item, sentence.index),
                agent=item.agent,
                round=item.round,
                field_path=item.field_path,
                sentence_index=sentence.index,
                start=sentence.start,
                end=sentence.end,
                text=sentence.text,
                kind=kind,
                numbers=numbers,
                source_cues=cues,
                cited_passage_ids=item.cited_passage_ids,
                source_citation_ids=item.source_citation_ids,
            )
        )
    return claims
