"""Macro Agent, offline: a fake structured model, synthetic evidence only."""

from __future__ import annotations

import ast
import json
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel

from app.agents.macro import (
    PROMPT_FILE,
    PROMPT_VERSION,
    MacroAgent,
    MacroAgentError,
    MacroDraft,
    build_macro_input,
    indicator_evidence,
)
from app.grounding import ClaimRegistry
from app.grounding.claim_extractor import extract_numbers
from app.schemas.common import RetrievedPassage, SourceCitation
from app.schemas.macro import MacroAgentInput, MacroAgentOutput, MacroIndicator

BACKEND = Path(__file__).resolve().parents[2]
MACRO_MODULE = BACKEND / "app" / "agents" / "macro.py"
NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
AS_OF = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
SECTORS = ["Commercial Banks", "Oil & Gas Exploration", "Cement", "Fertilizer",
           "Technology & Communication", "Textile"]


# ------------------------------------------------------------------ fakes

class FakeRunnable:
    def __init__(self, response: object) -> None:
        self.response = response
        self.calls: list[list[tuple[str, str]]] = []

    def invoke(self, messages: Sequence[tuple[str, str]]) -> object:
        self.calls.append(list(messages))
        return self.response


class FakeModel:
    def __init__(self, response: object) -> None:
        self.runnable = FakeRunnable(response)
        self.schemas: list[type[BaseModel]] = []

    def with_structured_output(self, schema: type[BaseModel]) -> FakeRunnable:
        self.schemas.append(schema)
        return self.runnable


# --------------------------------------------------------------- evidence

def _citation(sid: str, published: datetime | None = AS_OF) -> SourceCitation:
    return SourceCitation(source_id=sid, source_name=f"Synthetic {sid}",
                          published_at=published, retrieved_at=NOW)


def macro_input() -> MacroAgentInput:
    return MacroAgentInput(
        as_of=AS_OF,
        indicators=[MacroIndicator(
            indicator_name="policy rate", value=Decimal(11), unit="percent",
            dataset="synthetic_policy_rate", series_key="SYN.PR",
            observation_date=date(2026, 11, 1), published_at=datetime(2026, 11, 2, tzinfo=UTC),
            source_citation_id="src-rate")],
        source_citations=[_citation("src-mps"), _citation("src-cpi"), _citation("src-rate"),
                          _citation("src-unused")],
        retrieved_passages=[
            RetrievedPassage(passage_id="mps-1", source_citation_id="src-mps",
                             text="The Monetary Policy Committee kept the policy rate at "
                                  "11 percent. Inflation eased to 4.1 percent in October 2026."),
            RetrievedPassage(passage_id="cpi-1", source_citation_id="src-cpi",
                             text="CPI inflation was 4.1 percent in October 2026."),
        ],
    )


def _finding(finding: str, explanation: str, passages: list[str], sources: list[str],
             impact: str = "neutral") -> dict[str, Any]:
    return {"finding": finding, "impact": impact, "explanation": explanation,
            "passage_ids": passages, "source_citation_ids": sources}


def draft(findings: list[dict[str, Any]] | None = None,
          view_sources: list[str] | None = None) -> dict[str, Any]:
    vs = view_sources or ["src-mps"]
    return {
        "macro_stance": "neutral",
        "key_findings": findings if findings is not None else [
            _finding("The policy rate was held at 11 percent.",
                     "Stable rates may support bank margins.", ["mps-1"], ["src-mps"]),
            _finding("Inflation eased to 4.1 percent in October 2026.",
                     "Lower inflation may allow easing later.", ["cpi-1"], ["src-cpi"],
                     impact="positive"),
        ],
        "market_view": {
            "sector_views": [{"sector": s, "stance": "neutral", "confidence_score": 0.55,
                              "source_citation_ids": vs} for s in SECTORS],
            "overall_stock_view": {"view": "hold", "confidence_score": 0.5,
                                   "source_citation_ids": ["src-cpi"]},
        },
        "confidence_score": 0.6,
    }


def agent(response: object, mode: str = "block",
          registry: ClaimRegistry | None = None) -> tuple[MacroAgent, FakeModel]:
    model = FakeModel(response)
    return MacroAgent(model, lambda: NOW, model_id="fake:macro", enforcement_mode=mode,  # type: ignore[arg-type]
                      registry=registry), model


def test_from_groq_env_passes_low_reasoning_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class StubChatOpenAI(FakeModel):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(draft())
            captured.update(kwargs)

    langchain_openai = ModuleType("langchain_openai")
    langchain_openai.ChatOpenAI = StubChatOpenAI  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "langchain_openai", langchain_openai)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "test-model")

    result = MacroAgent.from_groq_env(now=lambda: NOW)

    assert isinstance(result, MacroAgent)
    assert captured["reasoning_effort"] == "low"
    assert captured["max_tokens"] == 900


def test_macro_payload_bounds_long_passages_and_keeps_all_evidence_ids() -> None:
    data = macro_input()
    long_text = "Opening evidence. " + ("middle evidence. " * 500) + " Closing evidence."
    data = data.model_copy(update={
        "retrieved_passages": [
            data.retrieved_passages[0].model_copy(update={"text": long_text}),
            data.retrieved_passages[1],
        ]
    })

    payload = MacroAgent.build_payload(data)
    passages = payload["passages"]
    assert isinstance(passages, list)
    assert len(passages) == 2
    assert passages[0]["passage_id"] == "mps-1"
    assert passages[0]["source_citation_id"] == "src-mps"
    assert len(passages[0]["text"]) <= 1_600
    assert "Opening evidence." in passages[0]["text"]
    assert "Closing evidence." in passages[0]["text"]
    assert "omitted to fit context budget" in passages[0]["text"]
    assert payload["allowed_source_citation_ids"] == [
        "src-cpi", "src-mps", "src-rate", "src-unused"
    ]


PARTLY_AND_FULLY_BLOCKED = [
    _finding("The policy rate was held at 11 percent.",
             "Stable rates may support banks. Inflation will fall to 3 percent.",
             ["mps-1"], ["src-mps"]),
    _finding("Reserves rose to USD 20 billion.", "That is 15 percent higher.",
             ["mps-1"], ["src-mps"]),
]


# ------------------------------------------------------------- happy path

def test_clean_output_is_accepted_and_valid() -> None:
    a, model = agent(draft())
    out = a.run(macro_input())
    assert isinstance(out, MacroAgentOutput)
    MacroAgentOutput.model_validate(out.model_dump())
    assert [f.passage_ids for f in out.key_findings] == [["mps-1"], ["cpi-1"]]
    assert {c.source_id for c in out.source_citations} == {"src-mps", "src-cpi"}  # only referenced
    assert len(out.market_view.sector_views) == 6
    assert out.confidence_score == Decimal("0.60")
    assert a.last_enforcement is not None
    assert a.last_enforcement.report.blocked_count == 0
    assert a.last_enforcement.report.mode == "block"
    assert a.last_enforcement.report.model_version == "fake:macro"
    assert model.schemas == [MacroDraft]
    assert PROMPT_VERSION == "macro_v2" and PROMPT_FILE.name == "macro_v2.md"


def test_exactly_one_model_call_even_when_everything_is_blocked() -> None:
    a, model = agent(draft())
    a.run(macro_input())
    assert len(model.runnable.calls) == 1
    bad, bad_model = agent(draft([_finding("Reserves were USD 99 billion.", "Up 50 percent.",
                                           ["mps-1"], ["src-mps"])]))
    with pytest.raises(MacroAgentError):
        bad.run(macro_input())
    assert len(bad_model.runnable.calls) == 1


def test_same_fake_gives_same_output() -> None:
    outs = [agent(draft())[0].run(macro_input()).model_dump_json() for _ in range(3)]
    assert len(set(outs)) == 1


# -------------------------------------------------------------- rejections

def test_unknown_citation_id_is_rejected() -> None:
    a, _ = agent(draft([_finding("Rates held.", "Steady.", ["mps-1"], ["src-mps", "src-ghost"])]))
    with pytest.raises(MacroAgentError, match="unknown sources"):
        a.run(macro_input())
    b, _ = agent(draft(view_sources=["src-ghost"]))
    with pytest.raises(MacroAgentError, match="market_view cites unknown"):
        b.run(macro_input())


def test_unresolved_passage_id_is_rejected() -> None:
    a, _ = agent(draft([_finding("Rates held.", "Steady.", ["ghost-p"], ["src-mps"])]))
    with pytest.raises(MacroAgentError, match="passage ids not in the input"):
        a.run(macro_input())


def test_passage_citation_must_be_listed() -> None:
    a, _ = agent(draft([_finding("Rates held.", "Steady.", ["cpi-1"], ["src-mps"])]))
    with pytest.raises(MacroAgentError, match="omits the citations"):
        a.run(macro_input())


def test_malformed_model_response_is_rejected() -> None:
    a, _ = agent({"macro_stance": "bullish"})
    with pytest.raises(MacroAgentError, match="invalid"):
        a.run(macro_input())


# --------------------------------------------------------------- grounding

def test_block_vs_log_only() -> None:
    blocked_agent, _ = agent(draft(PARTLY_AND_FULLY_BLOCKED), mode="block")
    log_agent, _ = agent(draft(PARTLY_AND_FULLY_BLOCKED), mode="log_only")
    blocked_out = blocked_agent.run(macro_input())
    log_out = log_agent.run(macro_input())

    # block: partly blocked finding keeps its visible text, fully blocked one removed
    assert [f.explanation for f in blocked_out.key_findings] == ["Stable rates may support banks."]
    # log_only: nothing removed
    assert [f.finding for f in log_out.key_findings] == [
        "The policy rate was held at 11 percent.", "Reserves rose to USD 20 billion."]
    assert log_out.key_findings[0].explanation.endswith("Inflation will fall to 3 percent.")

    b, lo = blocked_agent.last_enforcement, log_agent.last_enforcement
    assert b is not None and lo is not None
    assert (b.report.mode, lo.report.mode) == ("block", "log_only")
    assert [t.visible_text for t in b.texts] != [t.visible_text for t in lo.texts]
    for tb, tl in zip(b.texts, lo.texts, strict=True):
        assert tb.model_dump(exclude={"visible_text"}) == tl.model_dump(exclude={"visible_text"})
    assert [r.model_dump(exclude={"mode"}) for r in b.records] == [
        r.model_dump(exclude={"mode"}) for r in lo.records]
    assert b.report.blocked_count == lo.report.blocked_count == 3


def test_fully_blocked_finding_removed_but_kept_in_registry() -> None:
    registry = ClaimRegistry()
    a, _ = agent(draft(PARTLY_AND_FULLY_BLOCKED), registry=registry)
    out = a.run(macro_input())
    assert len(out.key_findings) == 1
    blocked_texts = {r.claim.text for r in registry.records() if r.blocked}
    assert blocked_texts == {"Inflation will fall to 3 percent.",
                             "Reserves rose to USD 20 billion.", "That is 15 percent higher."}
    assert all(r.claim.agent == "macro" and r.model_version == "fake:macro"
               for r in registry.records())
    assert any("Grounding (block)" in w for w in out.warnings)


def test_all_findings_blocked_raises_with_result_attached() -> None:
    a, _ = agent(draft([_finding("Reserves were USD 99 billion.", "Up 50 percent.",
                                 ["mps-1"], ["src-mps"])]))
    with pytest.raises(MacroAgentError) as info:
        a.run(macro_input())
    assert info.value.enforcement is not None
    assert info.value.enforcement is a.last_enforcement
    assert info.value.enforcement.report.blocked_count == 2
    assert len(a.registry.records()) == 2


def test_mode_read_once_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENFORCEMENT_MODE", "log_only")
    a = MacroAgent(FakeModel(draft()), lambda: NOW)
    monkeypatch.setenv("ENFORCEMENT_MODE", "block")
    assert a.enforcement_mode == "log_only"
    a.run(macro_input())
    assert a.last_enforcement is not None and a.last_enforcement.report.mode == "log_only"
    monkeypatch.setenv("ENFORCEMENT_MODE", "nonsense")
    with pytest.raises(ValueError):
        MacroAgent(FakeModel(draft()), lambda: NOW)


# ----------------------------------------------------------- isolation (Rule 1)

FORBIDDEN_NAMES = {
    "risk_profiler", "investor", "RiskConstraints", "RiskProfilerOutput", "RiskProfilerInput",
    "InvestorQuestionnaire", "ExistingHolding",
}


def forbidden_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [part for a in node.names for part in a.name.split(".")]
            names += [a.asname for a in node.names if a.asname]
        elif isinstance(node, ast.ImportFrom):
            names = (node.module or "").split(".") + [a.name for a in node.names]
            names += [a.asname for a in node.names if a.asname]
        elif isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, ast.Attribute):
            names = [node.attr]
        found += [f"line {node.lineno}: {n}" for n in names if n in FORBIDDEN_NAMES]
    return found


def test_macro_module_names_no_investor_schema() -> None:
    assert forbidden_in(MACRO_MODULE) == []


def test_ast_checker_catches_leaks(tmp_path: Path) -> None:
    leak = tmp_path / "leak.py"
    leak.write_text(
        "from app.schemas.risk_profiler import RiskProfilerOutput\n"
        "import app.schemas.investor\n"
        "from app.schemas import RiskConstraints as RC\n"
        "x = state.ExistingHolding\n",
        encoding="utf-8",
    )
    found = " ".join(forbidden_in(leak))
    for name in ("risk_profiler", "RiskProfilerOutput", "investor", "RiskConstraints",
                 "ExistingHolding"):
        assert name in found


def test_quant_does_not_import_macro_agent() -> None:
    for path in (BACKEND / "app" / "quant").rglob("*.py"):
        assert "app.agents" not in path.read_text(encoding="utf-8"), path


PROFILE_FIELDS = {"risk_level", "max_equity_pct", "min_liquidity_pct", "time_horizon",
                  "behavioral_flags", "capital", "investment_capital", "existing_holdings",
                  "holdings", "questionnaire", "constraints", "risk_constraints", "profile",
                  "investor"}


def _keys(obj: object) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _keys(v)}
    return set()


def test_payload_has_only_market_evidence() -> None:
    a, model = agent(draft())
    a.run(macro_input())
    (messages,) = model.runnable.calls
    assert [role for role, _ in messages] == ["system", "human"]
    payload = json.loads(messages[1][1])
    assert set(payload) == {"as_of", "universe_version", "sectors", "indicators", "passages",
                            "sources", "allowed_source_citation_ids", "allowed_passage_ids"}
    assert not _keys(payload) & PROFILE_FIELDS
    lowered = messages[1][1].lower()
    for word in PROFILE_FIELDS - {"investor"}:
        assert word not in lowered
    for word in ("max_equity_pct", "min_liquidity_pct", "behavioral_flags", "risk_level"):
        assert word not in messages[0][1]


# -------------------------------------------------------- build_macro_input

def _store(tmp_path: Path):  # type: ignore[no-untyped-def]
    from app.rag.embeddings.fake import FakeEmbeddingProvider
    from app.rag.store import IndexRecord, VectorStore

    provider = FakeEmbeddingProvider(dimension=32)
    store = VectorStore(persist_dir=tmp_path / "chroma", namespaces=("macro_sbp",))
    records = [
        IndexRecord("mps-a", "The policy rate was kept unchanged as inflation eased.",
                    "Synthetic MPS", datetime(2026, 11, 10, 10, 0, tzinfo=UTC)),
        IndexRecord("mps-b", "Reserves improved and the current account narrowed.",
                    "Synthetic MPS", datetime(2026, 11, 30, 11, 0, tzinfo=UTC)),
        IndexRecord("mps-late", "The policy rate was raised to contain inflation.",
                    "Synthetic MPS", datetime(2026, 11, 30, 18, 0, tzinfo=UTC)),
        IndexRecord("mps-next", "Inflation outlook worsened.",
                    "Synthetic MPS", datetime(2026, 12, 1, 9, 0, tzinfo=UTC)),
    ]
    store.build("macro_sbp", provider, records, "test-config")
    return store, provider


def _indicator() -> MacroIndicator:
    return MacroIndicator(
        indicator_name="policy rate", value=Decimal(11), unit="percent",
        dataset="synthetic_policy_rate", series_key="SYN.PR", observation_date=date(2026, 11, 1),
        published_at=datetime(2026, 11, 2, tzinfo=UTC), source_citation_id="src-rate")


def test_build_macro_input_from_real_retrieval_and_as_of_cutoff(tmp_path: Path) -> None:
    from app.rag.retrievers import retrieve

    store, provider = _store(tmp_path)
    result = retrieve("macro_sbp", "policy rate inflation", 10, date(2026, 11, 30),
                      store=store, provider=provider, retrieved_at=NOW)
    # day-level retrieval returns both same-day passages
    assert {p.passage_id for p in result.passages} == {"mps-a", "mps-b", "mps-late"}

    inp = build_macro_input(AS_OF, [_indicator()], result,
                            indicator_citations=[_citation("src-rate")])
    assert isinstance(inp, MacroAgentInput)
    MacroAgentInput.model_validate(inp.model_dump())
    ids = {p.passage_id for p in inp.retrieved_passages}
    assert ids == {"mps-a", "mps-b"}  # mps-late (18:00) is after as_of (12:00)
    assert "mps-next" not in ids
    assert {c.source_id for c in inp.source_citations} == {"mps-a", "mps-b", "src-rate"}
    for c in inp.source_citations:
        assert c.published_at is not None and c.published_at <= AS_OF


def test_build_macro_input_rejects_bad_inputs(tmp_path: Path) -> None:
    from app.rag.retrievers import retrieve

    store, provider = _store(tmp_path)
    result = retrieve("macro_sbp", "policy rate", 5, date(2026, 11, 30),
                      store=store, provider=provider, retrieved_at=NOW)
    with pytest.raises(ValueError, match="aware"):
        build_macro_input(datetime(2026, 11, 30), [_indicator()], result)  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # indicator citation missing from the input
        build_macro_input(AS_OF, [_indicator()], result)


# ------------------------------------------------------ indicator evidence
# The synthetic indicator line holds only name, value and unit, so the figure
# 11 can only come from the indicator's value; no real passage cited below
# contains 11.

RATE_PASSAGE_TEXT = "CPI inflation was 4.1 percent in October 2026."


def rate_indicator(series_key: str = "SYN.PR", value: str = "11",
                   observation_date: date = date(2026, 10, 1),
                   dataset: str = "synthetic_policy_rate") -> MacroIndicator:
    return MacroIndicator(
        indicator_name="policy rate", value=Decimal(value), unit="percent",
        dataset=dataset, series_key=series_key,
        observation_date=observation_date, published_at=datetime(2026, 11, 12, tzinfo=UTC),
        source_citation_id="src-rate")


def indicator_input(passage_id: str = "cpi-1",
                    indicators: list[MacroIndicator] | None = None) -> MacroAgentInput:
    return MacroAgentInput(
        as_of=AS_OF,
        indicators=indicators or [rate_indicator()],
        source_citations=[_citation("src-cpi"), _citation("src-rate")],
        retrieved_passages=[RetrievedPassage(passage_id=passage_id, source_citation_id="src-cpi",
                                             text=RATE_PASSAGE_TEXT)],
    )


SYNTHETIC_ID = "indicator::SYN.PR::2026-10-01::0"
CLEAN_CPI = _finding("CPI inflation was 4.1 percent in October 2026.",
                     "Lower inflation may help.", ["cpi-1"], ["src-cpi"])


def _rate_finding(number: str, sources: list[str], passages: list[str] | None = None
                  ) -> dict[str, Any]:
    return _finding(f"The policy rate is {number} percent.", "Rates look steady.",
                    passages or [], sources)


def _verdict_of(a: MacroAgent, text: str) -> tuple[bool, str, tuple[str, ...]]:
    assert a.last_enforcement is not None
    rec = next(r for r in a.last_enforcement.records if r.claim.text == text)
    return rec.blocked, rec.verdict.verdict, rec.claim.cited_passage_ids


def _view_draft(findings: list[dict[str, Any]]) -> dict[str, Any]:
    return draft(findings, view_sources=["src-cpi"])


def test_indicator_only_number_is_matched_when_indicator_is_cited() -> None:
    assert "11" not in extract_numbers(RATE_PASSAGE_TEXT)
    for passages in ([], ["cpi-1"]):
        sources = ["src-rate"] if not passages else ["src-cpi", "src-rate"]
        a, _ = agent(_view_draft([_rate_finding("11", sources, passages)]))
        out = a.run(indicator_input())
        assert out.key_findings[0].finding == "The policy rate is 11 percent."
        blocked, verdict, cited = _verdict_of(a, "The policy rate is 11 percent.")
        assert (blocked, verdict) == (False, "matched")
        assert SYNTHETIC_ID in cited
        assert a.last_enforcement is not None
        rec = next(r for r in a.last_enforcement.records if r.claim.text.startswith("The policy"))
        assert rec.verdict.supporting_passage_ids == (SYNTHETIC_ID,)


def test_wrong_number_citing_indicator_is_blocked() -> None:
    a, _ = agent(_view_draft([_rate_finding("12", ["src-rate"]), CLEAN_CPI]))
    out = a.run(indicator_input())
    blocked, verdict, cited = _verdict_of(a, "The policy rate is 12 percent.")
    assert (blocked, verdict) == (True, "unmatched")
    assert SYNTHETIC_ID in cited
    assert [f.finding for f in out.key_findings] == [CLEAN_CPI["finding"]]


def test_correct_number_without_indicator_citation_is_blocked() -> None:
    a, _ = agent(_view_draft([_rate_finding("11", ["src-cpi"], ["cpi-1"]), CLEAN_CPI]))
    out = a.run(indicator_input())
    blocked, verdict, cited = _verdict_of(a, "The policy rate is 11 percent.")
    assert (blocked, verdict) == (True, "unmatched")
    assert cited == ("cpi-1",)  # no access to the indicator line
    assert [f.finding for f in out.key_findings] == [CLEAN_CPI["finding"]]


def test_indicator_evidence_is_deterministic_unique_and_field_only() -> None:
    inp = indicator_input(indicators=[rate_indicator(), rate_indicator(value="11.50")])
    first, second = indicator_evidence(inp), indicator_evidence(inp)
    assert first == second
    assert [p.passage_id for p in first] == [SYNTHETIC_ID, "indicator::SYN.PR::2026-10-01::1"]
    assert first[0].text == "policy rate: 11 percent."
    assert first[1].text == "policy rate: 11.50 percent."
    assert all(p.source_citation_id == "src-rate" for p in first)
    # the only number in each line is the indicator's value
    assert [extract_numbers(p.text) for p in first] == [("11",), ("11.5",)]
    big = rate_indicator(value="1E+3")
    assert "1000 percent" in indicator_evidence(indicator_input(indicators=[big]))[0].text


def test_synthetic_id_colliding_with_real_passage_raises() -> None:
    inp = indicator_input(passage_id=SYNTHETIC_ID)
    with pytest.raises(MacroAgentError, match="collides"):
        indicator_evidence(inp)
    a, model = agent(_view_draft([_finding("Rates held.", "Steady.", [SYNTHETIC_ID],
                                            ["src-cpi"])]))
    with pytest.raises(MacroAgentError, match="collides"):
        a.run(inp)
    assert len(model.runnable.calls) == 1


def test_indicator_block_and_log_only_differ_only_in_visible_text_and_mode() -> None:
    findings = [_rate_finding("11", ["src-rate"]), _rate_finding("12", ["src-rate"]), CLEAN_CPI]
    findings[1] = {**findings[1], "explanation": "Rates may rise further."}
    b_agent, _ = agent(_view_draft(findings), mode="block")
    l_agent, _ = agent(_view_draft(findings), mode="log_only")
    b_out, l_out = b_agent.run(indicator_input()), l_agent.run(indicator_input())
    assert len(b_out.key_findings) == 2 and len(l_out.key_findings) == 3
    b, lo = b_agent.last_enforcement, l_agent.last_enforcement
    assert b is not None and lo is not None
    for tb, tl in zip(b.texts, lo.texts, strict=True):
        assert tb.model_dump(exclude={"visible_text"}) == tl.model_dump(exclude={"visible_text"})
    assert [t.visible_text for t in b.texts] != [t.visible_text for t in lo.texts]
    assert [r.model_dump(exclude={"mode"}) for r in b.records] == [
        r.model_dump(exclude={"mode"}) for r in lo.records]
    assert b.report.model_dump(exclude={"mode"}) == lo.report.model_dump(exclude={"mode"})
    assert b.report.blocked_count == 1


def test_output_passage_ids_stay_real_and_registry_shows_synthetic_ids() -> None:
    registry = ClaimRegistry()
    a, model = agent(_view_draft([_rate_finding("11", ["src-cpi", "src-rate"], ["cpi-1"])]),
                     registry=registry)
    out = a.run(indicator_input())
    MacroAgentOutput.model_validate(out.model_dump())
    ids = [pid for f in out.key_findings for pid in f.passage_ids]
    assert ids == ["cpi-1"]
    assert not any(pid.startswith("indicator::") for pid in ids)
    assert {c.source_id for c in out.source_citations} == {"src-cpi", "src-rate"}
    assert all(r.claim.cited_passage_ids == ("cpi-1", SYNTHETIC_ID) for r in registry.records())
    # synthetic passages are never sent to the model
    payload = json.loads(model.runnable.calls[0][1][1])
    assert [p["passage_id"] for p in payload["passages"]] == ["cpi-1"]
    assert "indicator::" not in model.runnable.calls[0][1][1]


def test_prompt_states_indicator_citation_rule() -> None:
    prompt = PROMPT_FILE.read_text(encoding="utf-8")
    assert "Figures from\n   `indicators` may be quoted exactly as supplied" in prompt
    assert "must also list that indicator's\n   `source_citation_id`" in prompt
    assert "copy it exactly as it appears in that evidence" in prompt
    assert "Do not write numerals as part of a name or label" in prompt
    assert "investor" in prompt.lower()  # only the existing "never about any investor" rule


# ------------------------------------- loophole: no digits from metadata
# Every indicator below is published 2026-11-12, so if dates or keys still
# reached the evidence text, 11 and 12 would be "found".


def test_month_of_observation_date_no_longer_supports_a_number() -> None:
    nov = rate_indicator(value="4", observation_date=date(2026, 11, 1))
    a, _ = agent(_view_draft([_rate_finding("11", ["src-rate"]), CLEAN_CPI]))
    out = a.run(indicator_input(indicators=[nov]))
    blocked, verdict, cited = _verdict_of(a, "The policy rate is 11 percent.")
    assert (blocked, verdict) == (True, "unmatched")
    assert "indicator::SYN.PR::2026-11-01::0" in cited
    assert [f.finding for f in out.key_findings] == [CLEAN_CPI["finding"]]


def test_correct_value_still_matches_with_november_observation() -> None:
    nov = rate_indicator(value="4", observation_date=date(2026, 11, 1))
    a, _ = agent(_view_draft([_rate_finding("4", ["src-rate"])]))
    out = a.run(indicator_input(indicators=[nov]))
    blocked, verdict, _ = _verdict_of(a, "The policy rate is 4 percent.")
    assert (blocked, verdict) == (False, "matched")
    assert out.key_findings[0].finding == "The policy rate is 4 percent."


@pytest.mark.parametrize(
    ("series_key", "dataset"),
    [("SYN.PR12", "synthetic_policy_rate"), ("SYN.PR", "policy_rate_12"),
     ("SYN.PR12", "policy_rate_12")],
)
def test_digits_in_series_key_or_dataset_do_not_support_a_claim(
    series_key: str, dataset: str
) -> None:
    ind = rate_indicator(series_key=series_key, dataset=dataset)
    assert indicator_evidence(indicator_input(indicators=[ind]))[0].text == (
        "policy rate: 11 percent."
    )
    a, _ = agent(_view_draft([_rate_finding("12", ["src-rate"]), CLEAN_CPI]))
    a.run(indicator_input(indicators=[ind]))
    blocked, verdict, cited = _verdict_of(a, "The policy rate is 12 percent.")
    assert (blocked, verdict) == (True, "unmatched")
    assert f"indicator::{series_key}::2026-10-01::0" in cited


def digit_metadata_indicator() -> MacroIndicator:
    return MacroIndicator(
        indicator_name="Treasury par yield, 10 Yr; FE-25 deposits; M2",
        value=Decimal("11"),
        unit="Index:_1997_Jan_100",
        dataset="synthetic_policy_rate",
        series_key="SYN.PR",
        observation_date=date(2026, 10, 1),
        published_at=datetime(2026, 11, 12, tzinfo=UTC),
        source_citation_id="src-rate",
    )


def test_indicator_name_and_unit_digits_are_spelled_out() -> None:
    evidence, = indicator_evidence(indicator_input(indicators=[digit_metadata_indicator()]))
    assert extract_numbers(evidence.text) == ("11",)


@pytest.mark.parametrize("wrong_number", ["10", "12", "25", "2", "100", "1997"])
def test_digits_in_indicator_name_and_unit_do_not_support_wrong_claims(
    wrong_number: str,
) -> None:
    indicator = digit_metadata_indicator()
    claim = f"The policy rate is {wrong_number} percent."
    a, _ = agent(_view_draft([_rate_finding(wrong_number, ["src-rate"]), CLEAN_CPI]))
    out = a.run(indicator_input(indicators=[indicator]))
    blocked, verdict, cited = _verdict_of(a, claim)
    assert (blocked, verdict) == (True, "unmatched")
    assert SYNTHETIC_ID in cited
    assert [f.finding for f in out.key_findings] == [CLEAN_CPI["finding"]]


def test_correct_value_matches_with_digits_in_indicator_metadata() -> None:
    indicator = digit_metadata_indicator()
    a, _ = agent(_view_draft([_rate_finding("11", ["src-rate"])]))
    out = a.run(indicator_input(indicators=[indicator]))
    blocked, verdict, cited = _verdict_of(a, "The policy rate is 11 percent.")
    assert (blocked, verdict) == (False, "matched")
    assert SYNTHETIC_ID in cited
    assert out.key_findings[0].finding == "The policy rate is 11 percent."
