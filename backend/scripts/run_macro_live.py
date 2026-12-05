"""Run only the Macro agent against Groq and save a diagnostic JSON record."""

from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent

# The demo keeps its Macro query, retrieval size, and selected-series keys at
# module scope. Importing those constants does not run its pipeline.
from scripts.run_pipeline_demo import (  # noqa: E402
    MACRO_QUERY,
    MACRO_RETRIEVAL_K,
    MACRO_SERIES_KEYS,
)

from app.agents.macro import MacroAgent, PROMPT_FILE, build_macro_input  # noqa: E402
from app.data.macro_indicators import load_macro_indicators  # noqa: E402
from app.orchestration.state import MarketAgentView  # noqa: E402
from app.rag.embeddings.sentence import SentenceTransformerProvider  # noqa: E402
from app.rag.retrievers import Retriever  # noqa: E402
from app.rag.store import VectorStore  # noqa: E402
from app.schemas.macro import MacroAgentInput  # noqa: E402

DEFAULT_AS_OF = date(2024, 6, 3)  # Same as the demo's default --as-of value.
DEFAULT_OUT = REPO_ROOT / "data" / "macro_live.json"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument(
        "--reasoning-effort", choices=("low", "medium", "high"), default=None
    )
    parser.add_argument("--k", type=int, default=MACRO_RETRIEVAL_K)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--raw", action="store_true")
    return parser.parse_args(argv)


def build_groq_model(
    model_name: str,
    api_key: str,
    *,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
) -> ChatOpenAI:
    kwargs: dict[str, Any] = {
        "model": model_name,
        "api_key": api_key,
        "base_url": GROQ_BASE_URL,
        "temperature": 0,
        "max_retries": 0,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    if reasoning_effort is not None:
        kwargs["reasoning_effort"] = reasoning_effort
    return ChatOpenAI(**kwargs)


def build_macro_input_for_demo(k: int) -> MacroAgentInput:
    """Build the same 12-indicator, point-in-time Macro input as the demo."""
    view = MarketAgentView(as_of_date=DEFAULT_AS_OF)
    now = datetime.now(timezone.utc)
    as_of = datetime.combine(view.as_of_date, datetime.min.time(), tzinfo=timezone.utc)
    indicators, citations = load_macro_indicators(
        as_of, data_root=REPO_ROOT / "data" / "macro"
    )
    by_key = {item.series_key: item for item in indicators}
    missing = [key for key in MACRO_SERIES_KEYS if key not in by_key]
    if missing:
        raise ValueError(
            "Required macro indicator series missing as of "
            f"{view.as_of_date}: {', '.join(missing)}"
        )
    selected = [by_key[key] for key in MACRO_SERIES_KEYS]
    citations_by_id = {citation.source_id: citation for citation in citations}
    selected_citations = []
    for indicator in selected:
        citation = citations_by_id.get(indicator.source_citation_id)
        if citation is None:
            raise ValueError(
                "Missing source citation for macro indicator "
                f"{indicator.series_key}: {indicator.source_citation_id}"
            )
        selected_citations.append(citation)

    # Match the demo's Retriever(VectorStore(), "macro_sbp", provider) setup.
    retriever = Retriever(
        VectorStore(), "macro_sbp", SentenceTransformerProvider()
    )
    retrieval = retriever.retrieve(
        MACRO_QUERY,
        k=k,
        as_of=view.as_of_date,
        retrieved_at=now,
    )
    return build_macro_input(
        as_of,
        selected,
        retrieval,
        indicator_citations=selected_citations,
    )


def _messages(agent: MacroAgent, macro_input: Any) -> list[tuple[str, str]]:
    payload = MacroAgent.build_payload(macro_input)
    return [
        ("system", agent._template),
        ("human", json.dumps(payload, ensure_ascii=False, sort_keys=True)),
    ]


def _response_metadata(response: Any) -> dict[str, Any]:
    metadata = getattr(response, "response_metadata", {}) or {}
    usage = getattr(response, "usage_metadata", {}) or {}
    result: dict[str, Any] = {}
    finish_reason = metadata.get("finish_reason")
    if finish_reason is not None:
        result["finish_reason"] = finish_reason
    if usage:
        result["usage_metadata"] = usage
    token_usage = metadata.get("token_usage")
    if token_usage is not None:
        result["token_usage"] = token_usage
    return result


def _safe_error(exc: Exception, api_key: str | None) -> str:
    message = str(exc)
    if api_key:
        message = message.replace(api_key, "[REDACTED]")
    return message


def _write_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out = args.out
    load_dotenv(REPO_ROOT / ".env")
    model_name = os.getenv("GROQ_MODEL")
    api_key = os.getenv("GROQ_API_KEY")
    record: dict[str, Any] = {
        "arguments": {
            "max_tokens": args.max_tokens,
            "reasoning_effort": args.reasoning_effort,
            "k": args.k,
            "out": str(out),
            "raw": args.raw,
        },
        "model": model_name,
        "k": args.k,
        "estimated_input_chars": None,
        "status": "failure",
        "error": None,
    }
    if not model_name or not api_key:
        missing = [
            name
            for name, value in (
                ("GROQ_MODEL", model_name),
                ("GROQ_API_KEY", api_key),
            )
            if not value
        ]
        record["error"] = {
            "type": "ConfigurationError",
            "message": f"Missing required Groq configuration: {', '.join(missing)}",
        }
        _write_record(out, record)
        print(record["error"]["message"])
        return 1

    model: ChatOpenAI | None = None
    agent = None
    messages = None
    try:
        model = build_groq_model(
            model_name,
            api_key,
            max_tokens=args.max_tokens,
            reasoning_effort=args.reasoning_effort,
        )
        agent = MacroAgent(
            model,
            lambda: datetime.now(timezone.utc),
            model_id=f"groq:{model_name}",
        )
        macro_input = build_macro_input_for_demo(args.k)
        messages = _messages(agent, macro_input)
        record["estimated_input_chars"] = sum(len(content) for _, content in messages)
        output = agent.run(macro_input)
        record["status"] = "success"
        record["macro_output"] = output.model_dump(mode="json")
    except Exception as exc:  # Save diagnostic failures, including API 400/413 errors.
        record["error"] = {
            "type": type(exc).__name__,
            "message": _safe_error(exc, api_key),
        }

    if args.raw and model is not None and agent is not None and messages is not None:
        try:
            # Structured-output parsing discards the provider's raw message metadata.
            raw_response = model.invoke(messages)
            record["raw_metadata"] = _response_metadata(raw_response)
            record["raw_content"] = getattr(raw_response, "content", None)
        except Exception as exc:
            record["raw_error"] = {
                "type": type(exc).__name__,
                "message": _safe_error(exc, api_key),
            }

    _write_record(out, record)
    if record["status"] == "failure":
        error = record["error"]
        print(f"Macro failed: {error['type']}: {error['message']}")
        return 1
    print(f"Macro succeeded; result saved to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
