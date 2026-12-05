from __future__ import annotations

import json
import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.grounding import (
    AgentText,
    ClaimRegistry,
    check_macro_passage_ids,
    enforce,
    enforcement_mode_from_env,
    extract_claims,
    texts_from_macro_output,
)
from app.grounding.enforcement import ENV_VAR
from app.schemas.common import RetrievedPassage, SourceCitation
from app.schemas.macro import (
    MacroAgentInput,
    MacroAgentOutput,
    MacroFinding,
    MacroIndicator,
)
from app.schemas.market_view import MarketView, OverallStockView, SectorMarketView

from .conftest import MODEL, NOW

SECTORS = ["Commercial Banks", "Oil & Gas Exploration", "Cement", "Fertilizer",
           "Technology & Communication", "Textile"]


def _texts() -> list[AgentText]:
    return [
        AgentText(
            agent="macro", round=1, field_path="key_findings[0].finding",
            text="The policy rate was held at 11 percent. The rate is 12 percent. "
                 "Easing may support equities.",
            cited_passage_ids=("sbp-mps-1",),
        ),
        AgentText(
            agent="sector", round=1, field_path="summary",
            text="The SBP raised the policy rate.",
            cited_passage_ids=("sbp-mps-1",),
        ),
        AgentText(
            agent="sector", round=2, field_path="rebuttal",
            text="According to the PBS, CPI inflation eased. Banks look resilient.",
            cited_passage_ids=("pbs-cpi-1", "ghost-7"),
        ),
    ]


def _run(mode: str, passages: list[RetrievedPassage], registry: ClaimRegistry | None = None):  # type: ignore[no-untyped-def]
    if registry is None:
        registry = ClaimRegistry()
    return enforce(_texts(), passages, mode, MODEL, NOW, registry)  # type: ignore[arg-type]


# --- modes ------------------------------------------------------------------

def test_block_mode_removes_unmatched_hard_claims(passages: list[RetrievedPassage]) -> None:
    result = _run("block", passages)
    first, second, third = result.texts
    assert first.blocked_claim_ids == ("macro|r1|key_findings[0].finding|s1",)
    assert first.visible_text == "The policy rate was held at 11 percent. Easing may support equities."
    assert second.visible_text is None  # nothing left
    assert third.blocked_claim_ids == ()
    assert third.visible_text == third.original_text


def test_qualitative_is_flagged_never_blocked(passages: list[RetrievedPassage]) -> None:
    for mode in ("block", "log_only"):
        result = _run(mode, passages)
        qual = [r for r in result.records if r.claim.kind == "qualitative"]
        assert qual and all(r.verdict.verdict == "flagged_qualitative" for r in qual)
        assert not any(r.blocked for r in qual)
        assert "Easing may support equities." in (result.texts[0].visible_text or "")


def test_block_and_log_only_differ_only_in_visible_text(passages: list[RetrievedPassage]) -> None:
    block, log_only = _run("block", passages), _run("log_only", passages)
    for b, lo in zip(block.texts, log_only.texts, strict=True):
        assert b.model_dump(exclude={"visible_text"}) == lo.model_dump(exclude={"visible_text"})
        assert lo.visible_text == lo.original_text
    assert [b.visible_text for b in block.texts] != [lo.visible_text for lo in log_only.texts]
    for rb, rl in zip(block.records, log_only.records, strict=True):
        assert rb.model_dump(exclude={"mode"}) == rl.model_dump(exclude={"mode"})
    assert block.report.model_dump(exclude={"mode"}) == log_only.report.model_dump(exclude={"mode"})
    assert (block.report.mode, log_only.report.mode) == ("block", "log_only")
    assert block.report.blocked_count == log_only.report.blocked_count == 2


def test_log_only_logs_would_be_blocks_identically(
    passages: list[RetrievedPassage], caplog: pytest.LogCaptureFixture
) -> None:
    messages = {}
    for mode in ("block", "log_only"):
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.grounding.enforcement"):
            _run(mode, passages)
        messages[mode] = [
            json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records
            if r.getMessage().startswith("grounding.blocked ")
        ]
    assert len(messages["block"]) == len(messages["log_only"]) == 2
    for b, lo in zip(messages["block"], messages["log_only"], strict=True):
        assert b.pop("mode") == "block" and lo.pop("mode") == "log_only"
        assert b == lo


# --- logging and registry ----------------------------------------------------

def test_blocked_claim_logged_with_all_fields(
    passages: list[RetrievedPassage], caplog: pytest.LogCaptureFixture
) -> None:
    registry = ClaimRegistry()
    with caplog.at_level(logging.WARNING, logger="app.grounding.enforcement"):
        _run("block", passages, registry)
    blocked = [r for r in registry.records() if r.blocked]
    rec = next(r for r in blocked if r.claim.agent == "sector")
    assert rec.claim.agent == "sector"
    assert rec.claim.round == 1
    assert rec.claim.text == "The SBP raised the policy rate."
    assert rec.timestamp == NOW and rec.timestamp.tzinfo is not None
    assert rec.model_version == MODEL
    assert rec.claim.kind == "attributed"
    assert rec.claim.cited_passage_ids == ("sbp-mps-1",)
    assert rec.verdict.verdict == "unmatched"
    assert "SBP" in rec.verdict.reason
    logged = [json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records
              if r.getMessage().startswith("grounding.blocked ")]
    assert any(
        d["claim"]["agent"] == "sector" and d["claim"]["round"] == 1
        and d["claim"]["text"] == rec.claim.text and d["model_version"] == MODEL
        and d["claim"]["kind"] == "attributed" and d["claim"]["cited_passage_ids"] == ["sbp-mps-1"]
        and d["verdict"]["reason"] and datetime.fromisoformat(d["timestamp"]) == NOW
        for d in logged
    )


def test_nothing_silently_dropped(passages: list[RetrievedPassage]) -> None:
    registry = ClaimRegistry()
    result = _run("block", passages, registry)
    extracted = sum(len(extract_claims(t)) for t in _texts())
    assert extracted == len(registry) == len(result.records) == result.report.total_claims == 6
    assert sum(c.count for c in result.report.counts) == extracted
    all_ids = [cid for t in result.texts for cid in t.claim_ids]
    assert all_ids == [r.claim.claim_id for r in registry.records()]


def test_report_counts(passages: list[RetrievedPassage]) -> None:
    report = _run("block", passages).report
    counts = {(c.kind, c.verdict): c.count for c in report.counts}
    assert counts == {
        ("numeric", "matched"): 1, ("numeric", "unmatched"): 1,
        ("attributed", "matched"): 1, ("attributed", "unmatched"): 1,
        ("qualitative", "flagged_qualitative"): 2,
    }
    assert (report.blocked_count, report.flagged_count) == (2, 2)
    assert report.model_version == MODEL and report.generated_at == NOW


def test_registry_is_append_only() -> None:
    registry = ClaimRegistry()
    public = {n for n in dir(registry) if not n.startswith("_")}
    assert public == {"append", "append_violation", "records", "violations", "write_jsonl"}
    for name in ("__setitem__", "__delitem__", "__iadd__"):
        assert not hasattr(registry, name)
    with pytest.raises(AttributeError):
        registry.extra = 1  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        registry.append("not a record")  # type: ignore[arg-type]


def test_records_are_frozen_and_returned_as_tuples(passages: list[RetrievedPassage]) -> None:
    registry = ClaimRegistry()
    _run("block", passages, registry)
    records = registry.records()
    assert isinstance(records, tuple)
    with pytest.raises(ValidationError):
        records[0].blocked = False  # type: ignore[misc]
    with pytest.raises(ValidationError):
        records[0].claim.text = "edited"  # type: ignore[misc]
    assert len(registry.records()) == len(records)


def test_write_jsonl_only_when_called_and_appends(
    passages: list[RetrievedPassage], tmp_path: Path
) -> None:
    registry = ClaimRegistry()
    before = set(tmp_path.rglob("*"))
    _run("block", passages, registry)
    assert set(tmp_path.rglob("*")) == before
    target = tmp_path / "claims.jsonl"
    target.write_text("existing line\n", encoding="utf-8")
    written = registry.write_jsonl(target)
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "existing line"
    assert written == len(lines) - 1 == len(registry) + len(registry.violations())
    kinds = [json.loads(line)["record_type"] for line in lines[1:]]
    assert kinds.count("claim") == len(registry)
    assert kinds.count("passage_id_violation") == 1


# --- ENFORCEMENT_MODE --------------------------------------------------------

def test_mode_default_is_block() -> None:
    assert enforcement_mode_from_env({}) == "block"


@pytest.mark.parametrize("value", ["block", "log_only"])
def test_mode_valid_values(value: str) -> None:
    assert enforcement_mode_from_env({ENV_VAR: value}) == value


@pytest.mark.parametrize("value", ["", "BLOCK", " block", "log-only", "off", "none"])
def test_mode_invalid_value_raises(value: str) -> None:
    with pytest.raises(ValueError, match=ENV_VAR):
        enforcement_mode_from_env({ENV_VAR: value})


def test_mode_reads_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "log_only")
    assert enforcement_mode_from_env() == "log_only"
    monkeypatch.setenv(ENV_VAR, "nope")
    with pytest.raises(ValueError):
        enforcement_mode_from_env()
    monkeypatch.delenv(ENV_VAR)
    assert enforcement_mode_from_env() == "block"


def test_enforce_rejects_bad_arguments(passages: list[RetrievedPassage]) -> None:
    with pytest.raises(ValueError):
        enforce(_texts(), passages, "off", MODEL, NOW, ClaimRegistry())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="aware"):
        enforce(_texts(), passages, "block", MODEL, datetime(2026, 12, 4), ClaimRegistry())
    with pytest.raises(ValueError):
        enforce(_texts(), passages, "block", " ", NOW, ClaimRegistry())
    dup = _texts() + [_texts()[0]]
    with pytest.raises(ValueError, match="unique"):
        enforce(dup, passages, "block", MODEL, NOW, ClaimRegistry())


# --- passage id resolution ----------------------------------------------------

def test_unresolved_passage_ids_are_logged_violations(
    passages: list[RetrievedPassage], caplog: pytest.LogCaptureFixture
) -> None:
    registry = ClaimRegistry()
    with caplog.at_level(logging.WARNING, logger="app.grounding.enforcement"):
        result = _run("log_only", passages, registry)
    assert [(v.agent, v.round, v.field_path, v.passage_id) for v in result.violations] == [
        ("sector", 2, "rebuttal", "ghost-7")
    ]
    assert registry.violations() == result.violations
    assert result.report.unresolved_passage_id_count == 1
    assert any("grounding.passage_id_violation" in r.getMessage() and "ghost-7" in r.getMessage()
               for r in caplog.records)


def _citation() -> SourceCitation:
    return SourceCitation(source_id="syn-sbp-mps", source_name="Synthetic SBP", retrieved_at=NOW)


def _macro_output(passage_ids: list[str]) -> MacroAgentOutput:
    views = [SectorMarketView(sector=s, stance="neutral", confidence_score=Decimal("0.5"),
                              source_citation_ids=["syn-sbp-mps"]) for s in SECTORS]
    return MacroAgentOutput(
        status="success",
        as_of=NOW,
        macro_stance="neutral",
        key_findings=[
            MacroFinding(finding="The policy rate was held at 11 percent.", impact="neutral",
                         explanation="Stable rates may help banks. The rate is 9 percent.",
                         source_citation_ids=["syn-sbp-mps"], passage_ids=passage_ids),
        ],
        market_view=MarketView(sector_views=views, overall_stock_view=OverallStockView(
            view="hold", confidence_score=Decimal("0.5"), source_citation_ids=["syn-sbp-mps"])),
        confidence_score=Decimal("0.5"),
        source_citations=[_citation()],
    )


def test_texts_from_macro_output_and_fake_agent_run(passages: list[RetrievedPassage]) -> None:
    output = _macro_output(["sbp-mps-1"])
    texts = texts_from_macro_output(output, round=1)
    assert [(t.field_path, t.cited_passage_ids, t.source_citation_ids) for t in texts] == [
        ("key_findings[0].finding", ("sbp-mps-1",), ("syn-sbp-mps",)),
        ("key_findings[0].explanation", ("sbp-mps-1",), ("syn-sbp-mps",)),
    ]
    result = enforce(texts, passages, "block", MODEL, NOW, ClaimRegistry())
    assert result.texts[0].visible_text == "The policy rate was held at 11 percent."
    assert result.texts[1].visible_text == "Stable rates may help banks."


def test_check_macro_passage_ids(passages: list[RetrievedPassage]) -> None:
    macro_input = MacroAgentInput(
        as_of=NOW,
        indicators=[MacroIndicator(indicator_name="policy rate", value=Decimal(11), unit="%",
                                   dataset="syn", series_key="syn", observation_date=NOW.date(),
                                   published_at=NOW, source_citation_id="syn-sbp-mps")],
        source_citations=[_citation()],
        retrieved_passages=[p.model_copy(update={"source_citation_id": "syn-sbp-mps"})
                            for p in passages if p.passage_id == "sbp-mps-1"],
    )
    assert check_macro_passage_ids(_macro_output(["sbp-mps-1"]), macro_input) == []
    assert check_macro_passage_ids(_macro_output(["sbp-mps-1", "made-up"]), macro_input) == [
        "key_findings[0]: made-up"
    ]


# --- determinism --------------------------------------------------------------

def test_enforcement_is_deterministic(passages: list[RetrievedPassage]) -> None:
    runs = [_run("block", passages) for _ in range(3)]
    dumps = {r.model_dump_json() for r in runs}
    assert len(dumps) == 1
