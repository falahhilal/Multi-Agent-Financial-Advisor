"""Macro Analysis Agent: macro evidence -> MacroAgentOutput.

Profile-blind (CLAUDE.md Rule 1): the agent receives a MacroAgentInput only
(indicators, retrieved passages, source citations). It fetches nothing and
does not call the retriever; ``build_macro_input`` turns a retrieval result
plus caller-supplied indicators into that input.

One structured model call per run; the shared provider gate serializes Groq
calls and retries only transient 429 rate-limit responses a bounded number of
times. After contract validation every finding is passed through grounding:

* ``block`` mode: blocked sentences are cut from the finding text. A finding
  whose ``finding`` or ``explanation`` is fully blocked is removed (both
  fields are required by the contract). If no finding survives, the run
  fails with ``MacroAgentError`` carrying the EnforcementResult.
* ``log_only`` mode: nothing is removed; verdicts are recorded identically.

Every blocked claim stays in the ClaimRegistry and the log. The enforcement
result of the last run is ``self.last_enforcement``.

Indicator evidence: grounding sees, besides the retrieved passages, one
synthetic passage per indicator (``indicator_evidence``), whose text holds
only that indicator's own fields. A finding may use it only if the finding
lists the indicator's ``source_citation_id``. Synthetic passages are not
sent to the model and never appear in the output's ``passage_ids``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from app.agents.provider import invoke_provider
from app.grounding import (
    AgentText,
    ClaimRegistry,
    EnforcementMode,
    EnforcementResult,
    check_macro_passage_ids,
    enforce,
    enforcement_mode_from_env,
    texts_from_macro_output,
)
from app.schemas.common import (
    ContractModel,
    NonEmptyString,
    RetrievedPassage,
    SourceCitation,
)
from app.schemas.macro import MacroAgentInput, MacroAgentOutput, MacroIndicator
from app.schemas.market_view import SectorName

if TYPE_CHECKING:
    from app.rag.retrievers import RetrievalResult

PROMPT_FILE = Path(__file__).parent / "prompts" / "macro_v2.md"
PROMPT_VERSION = "macro_v2"

SECTORS: tuple[SectorName, ...] = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)

# Keep complete evidence identifiers and a bounded excerpt from each retrieved
# passage. Three passages at this limit keep the request well below Groq's TPM
# ceiling while retaining both the lead and concluding evidence of long text.
MAX_PASSAGE_CHARS = 1_600


# ---------------------------------------------------------------- drafts
# Simple draft types, as in sector.py, so Groq's structured output accepts
# the schema; the contract models are validated from them afterwards.


class DraftFinding(ContractModel):
    finding: NonEmptyString
    impact: Literal["positive", "negative", "mixed", "neutral"]
    explanation: NonEmptyString
    source_citation_ids: list[NonEmptyString] = Field(min_length=1)
    passage_ids: list[NonEmptyString] = Field(default_factory=list)


class DraftSectorView(ContractModel):
    sector: SectorName
    stance: Literal["overweight", "neutral", "underweight"]
    confidence_score: float = Field(ge=0, le=1)
    source_citation_ids: list[NonEmptyString] = Field(min_length=1)


class DraftOverallStockView(ContractModel):
    view: Literal["reduce", "hold", "increase"]
    confidence_score: float = Field(ge=0, le=1)
    source_citation_ids: list[NonEmptyString] = Field(min_length=1)


class DraftMarketView(ContractModel):
    schema_version: Literal["2.0"] = "2.0"
    universe_version: Literal["psx_v1"] = "psx_v1"
    sector_views: list[DraftSectorView] = Field(min_length=6, max_length=6)
    overall_stock_view: DraftOverallStockView


class MacroDraft(ContractModel):
    """Groq-compatible structured response before contract validation."""

    macro_stance: Literal["hawkish", "neutral", "dovish"]
    key_findings: list[DraftFinding] = Field(min_length=1)
    market_view: DraftMarketView
    confidence_score: float = Field(ge=0, le=1)
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------- protocol


class StructuredOutputRunnable(Protocol):
    def invoke(self, messages: Sequence[tuple[str, str]]) -> object: ...


class StructuredChatModel(Protocol):
    def with_structured_output(
        self, schema: type[BaseModel]
    ) -> StructuredOutputRunnable: ...


class MacroAgentError(RuntimeError):
    """Raised when macro analysis cannot be completed safely."""

    def __init__(
        self, message: str, enforcement: EnforcementResult | None = None
    ) -> None:
        super().__init__(message)
        self.enforcement = enforcement


def _q(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _utc_now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------ input build


def build_macro_input(
    as_of: AwareDatetime,
    indicators: list[MacroIndicator],
    result: RetrievalResult,
    *,
    indicator_citations: Sequence[SourceCitation] = (),
) -> MacroAgentInput:
    """Pure: a RetrievalResult plus caller-supplied indicators -> input.

    Point in time (Rule 6): retrieval filters by day, the input by instant,
    so a passage whose citation was published after ``as_of`` is excluded
    here, and a passage whose citation has no publication time is refused.
    Indicators cite ids that must be in ``indicator_citations`` or among the
    retrieved citations; MacroAgentInput rejects indicators published after
    ``as_of``.
    """
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if len(result.passages) != len(result.citations):
        raise ValueError("retrieval result has unequal passages and citations")

    citations: dict[str, SourceCitation] = {}
    passages = []
    for passage, citation in zip(result.passages, result.citations, strict=True):
        if passage.source_citation_id != citation.source_id:
            raise ValueError(f"passage {passage.passage_id} has a mismatched citation")
        if citation.published_at is None:
            raise ValueError(f"passage {passage.passage_id} has no publication time")
        if citation.published_at > as_of:
            continue
        passages.append(passage)
        citations.setdefault(citation.source_id, citation)
    for citation in indicator_citations:
        citations.setdefault(citation.source_id, citation)

    return MacroAgentInput(
        as_of=as_of,
        indicators=indicators,
        source_citations=list(citations.values()),
        retrieved_passages=passages,
    )


# ------------------------------------------------------- indicator evidence

INDICATOR_PASSAGE_PREFIX = "indicator::"

_DIGIT_WORDS = str.maketrans(
    {str(index): word for index, word in enumerate(
        ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    )}
)


def digitless(text: str) -> str:
    """Spell every digit individually so metadata cannot supply numeric evidence."""
    return text.translate(_DIGIT_WORDS)


def indicator_line(indicator: MacroIndicator) -> str:
    """Deterministic text from the indicator's name, value and unit only.

    Dataset, series key and dates are deliberately left out: any digits in
    them would otherwise count as numeric evidence for a citing finding.
    """
    return (
        f"{digitless(indicator.indicator_name)}: "
        f"{format(indicator.value, 'f')} {digitless(indicator.unit)}."
    )


def indicator_evidence(macro_input: MacroAgentInput) -> list[RetrievedPassage]:
    """Pure: one synthetic evidence passage per indicator, for grounding only.

    These are never sent to the model and never appear in the output's
    ``passage_ids``. Raises MacroAgentError if a synthetic id collides with a
    real retrieved passage id.
    """
    real = {p.passage_id for p in macro_input.retrieved_passages}
    passages: list[RetrievedPassage] = []
    for index, indicator in enumerate(macro_input.indicators):
        passage_id = (
            f"{INDICATOR_PASSAGE_PREFIX}{indicator.series_key}::"
            f"{indicator.observation_date.isoformat()}::{index}"
        )
        if passage_id in real:
            raise MacroAgentError(
                f"synthetic indicator passage id collides with a real passage: {passage_id}"
            )
        passages.append(
            RetrievedPassage(
                passage_id=passage_id,
                text=indicator_line(indicator),
                source_citation_id=indicator.source_citation_id,
            )
        )
    return passages


def grounding_texts(
    output: MacroAgentOutput, synthetic: Sequence[RetrievedPassage]
) -> list[AgentText]:
    """Texts to enforce: each finding cites its real passages plus the
    synthetic indicator passages whose citation id the finding lists. A
    finding that does not cite an indicator's source gets no access to it."""
    texts: list[AgentText] = []
    for text in texts_from_macro_output(output):
        linked = tuple(
            p.passage_id for p in synthetic if p.source_citation_id in text.source_citation_ids
        )
        texts.append(
            AgentText(
                agent=text.agent,
                round=text.round,
                field_path=text.field_path,
                text=text.text,
                cited_passage_ids=(*text.cited_passage_ids, *linked),
                source_citation_ids=text.source_citation_ids,
            )
        )
    return texts


# ------------------------------------------------------------------ agent


class MacroAgent:
    """Profile-blind Macro Analysis Agent. The chat model and the clock are
    injected so the agent runs offline and deterministically in tests."""

    def __init__(
        self,
        model: StructuredChatModel,
        now: Callable[[], datetime],
        *,
        model_id: str = "unspecified",
        enforcement_mode: EnforcementMode | None = None,
        registry: ClaimRegistry | None = None,
    ) -> None:
        mode = enforcement_mode_from_env() if enforcement_mode is None else enforcement_mode
        if mode not in ("block", "log_only"):
            raise ValueError(f"unknown enforcement mode {mode!r}")
        self._model = model.with_structured_output(MacroDraft)
        self._template = PROMPT_FILE.read_text(encoding="utf-8")
        self._now = now
        self.model_id = model_id
        self.enforcement_mode: EnforcementMode = mode
        self.registry = registry if registry is not None else ClaimRegistry()
        self.last_enforcement: EnforcementResult | None = None

    @classmethod
    def from_groq_env(cls, now: Callable[[], datetime] | None = None) -> MacroAgent:
        """Groq through its OpenAI-compatible API, as the Debate Agent does.

        Requires GROQ_API_KEY and GROQ_MODEL in the environment.
        """
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI

        load_dotenv()
        api_key = os.getenv("GROQ_API_KEY")
        model_name = os.getenv("GROQ_MODEL")
        if not api_key:
            raise MacroAgentError("GROQ_API_KEY is not configured")
        if not model_name:
            raise MacroAgentError("GROQ_MODEL is not configured")
        return cls(
            ChatOpenAI(
                model=model_name,
                api_key=api_key,
                base_url="https://api.groq.com/openai/v1",
                temperature=0,
                timeout=60,
                max_retries=0,
                max_tokens=2500,
                reasoning_effort="low",
            ),
            now or _utc_now,
            model_id=f"groq:{model_name}",
        )

    # ----------------------------------------------------------------- run

    def run(self, macro_input: MacroAgentInput) -> MacroAgentOutput:
        self.last_enforcement = None
        payload = self.build_payload(macro_input)
        response = invoke_provider(
            self._model,
            [
                ("system", self._template),
                ("human", json.dumps(payload, ensure_ascii=False, sort_keys=True)),
            ],
        )
        try:
            draft = MacroDraft.model_validate(response)
        except ValidationError as exc:
            raise MacroAgentError("The model returned an invalid Macro response") from exc

        output = self._to_output(draft, macro_input)

        unresolved = check_macro_passage_ids(output, macro_input)
        if unresolved:  # already rejected in _to_output; kept as a backstop
            raise MacroAgentError(f"Unresolved passage ids: {unresolved}")

        now = self._now()
        if now.tzinfo is None:
            raise MacroAgentError("the injected clock must return an aware datetime")
        synthetic = indicator_evidence(macro_input)
        result = enforce(
            grounding_texts(output, synthetic),
            [*macro_input.retrieved_passages, *synthetic],
            self.enforcement_mode,
            self.model_id,
            now,
            self.registry,
        )
        self.last_enforcement = result
        return self._apply(output, result)

    # ------------------------------------------------------------- payload

    @staticmethod
    def build_payload(macro_input: MacroAgentInput) -> dict[str, object]:
        """The only data sent to the model: market evidence from the input."""
        return {
            "as_of": macro_input.as_of.isoformat(),
            "universe_version": "psx_v1",
            "sectors": list(SECTORS),
            "indicators": [
                {
                    "indicator_name": i.indicator_name,
                    "value": str(i.value),
                    "unit": i.unit,
                    "dataset": i.dataset,
                    "series_key": i.series_key,
                    "observation_date": i.observation_date.isoformat(),
                    "published_at": i.published_at.isoformat(),
                    "source_citation_id": i.source_citation_id,
                }
                for i in macro_input.indicators
            ],
            "passages": [
                {
                    "passage_id": p.passage_id,
                    "source_citation_id": p.source_citation_id,
                    "text": _bounded_excerpt(p.text),
                }
                for p in macro_input.retrieved_passages
            ],
            "sources": [
                {"source_id": c.source_id}
                for c in macro_input.source_citations
            ],
            "allowed_source_citation_ids": sorted(
                c.source_id for c in macro_input.source_citations
            ),
            "allowed_passage_ids": sorted(
                p.passage_id for p in macro_input.retrieved_passages
            ),
        }
    # ---------------------------------------------------------- validation

    @staticmethod
    def _to_output(draft: MacroDraft, macro_input: MacroAgentInput) -> MacroAgentOutput:
        citations = {c.source_id: c for c in macro_input.source_citations}
        passages = {p.passage_id: p for p in macro_input.retrieved_passages}
        referenced: set[str] = set()

        for i, f in enumerate(draft.key_findings):
            unknown = sorted(set(f.source_citation_ids) - set(citations))
            if unknown:
                raise MacroAgentError(f"key_findings[{i}] cites unknown sources {unknown}")
            ghosts = sorted(set(f.passage_ids) - set(passages))
            if ghosts:
                raise MacroAgentError(
                    f"key_findings[{i}] cites passage ids not in the input {ghosts}"
                )
            missing = sorted(
                {passages[p].source_citation_id for p in f.passage_ids}
                - set(f.source_citation_ids)
            )
            if missing:
                raise MacroAgentError(
                    f"key_findings[{i}] omits the citations of its passages {missing}"
                )
            referenced.update(f.source_citation_ids)

        view_ids = [s.source_citation_ids for s in draft.market_view.sector_views]
        view_ids.append(draft.market_view.overall_stock_view.source_citation_ids)
        for ids in view_ids:
            unknown = sorted(set(ids) - set(citations))
            if unknown:
                raise MacroAgentError(f"market_view cites unknown sources {unknown}")
            referenced.update(ids)

        mv = draft.market_view
        data = {
            "status": "success",
            "as_of": macro_input.as_of,
            "macro_stance": draft.macro_stance,
            "key_findings": [f.model_dump() for f in draft.key_findings],
            "market_view": {
                "schema_version": mv.schema_version,
                "universe_version": mv.universe_version,
                "sector_views": [
                    {**s.model_dump(), "confidence_score": _q(s.confidence_score)}
                    for s in mv.sector_views
                ],
                "overall_stock_view": {
                    **mv.overall_stock_view.model_dump(),
                    "confidence_score": _q(mv.overall_stock_view.confidence_score),
                },
            },
            "confidence_score": _q(draft.confidence_score),
            "source_citations": [
                c.model_dump() for sid, c in citations.items() if sid in referenced
            ],
            "warnings": list(dict.fromkeys(draft.warnings)),
        }
        try:
            return MacroAgentOutput.model_validate(data)
        except ValidationError as exc:
            raise MacroAgentError("The Macro response does not meet the contract") from exc

    # ----------------------------------------------------------- grounding

    def _apply(self, output: MacroAgentOutput, result: EnforcementResult) -> MacroAgentOutput:
        blocked = result.report.blocked_count
        if self.enforcement_mode == "log_only":
            note = (
                f"Grounding (log_only): {blocked} unsupported claim(s) logged, "
                "not removed."
            )
            return output.model_copy(update={"warnings": [*output.warnings, note]})

        visible = {t.field_path: t.visible_text for t in result.texts}
        kept = []
        removed = 0
        for i, f in enumerate(output.key_findings):
            finding = visible[f"key_findings[{i}].finding"]
            explanation = visible[f"key_findings[{i}].explanation"]
            if finding is None or explanation is None:
                removed += 1
                continue
            kept.append(f.model_copy(update={"finding": finding, "explanation": explanation}))
        if not kept:
            raise MacroAgentError(
                "Every macro finding was blocked by grounding", enforcement=result
            )

        referenced = {i for f in kept for i in f.source_citation_ids}
        referenced.update(i for s in output.market_view.sector_views for i in s.source_citation_ids)
        referenced.update(output.market_view.overall_stock_view.source_citation_ids)
        warnings = list(output.warnings)
        if blocked:
            warnings.append(
                f"Grounding (block): {blocked} unsupported claim(s) removed; "
                f"{removed} finding(s) dropped entirely. See the claim registry."
            )
        data = output.model_dump()
        data.update(
            key_findings=[f.model_dump() for f in kept],
            source_citations=[
                c.model_dump() for c in output.source_citations if c.source_id in referenced
            ],
            warnings=warnings,
        )
        return MacroAgentOutput.model_validate(data)


def _bounded_excerpt(text: str) -> str:
    """Preserve a long passage's opening and ending with an explicit marker."""
    if len(text) <= MAX_PASSAGE_CHARS:
        return text
    marker = "\n[Middle of retrieved passage omitted to fit context budget]\n"
    available = MAX_PASSAGE_CHARS - len(marker)
    opening = (available * 2) // 3
    ending = available - opening
    return f"{text[:opening].rstrip()}{marker}{text[-ending:].lstrip()}"
