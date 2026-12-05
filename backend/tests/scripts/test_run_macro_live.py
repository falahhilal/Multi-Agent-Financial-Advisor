from __future__ import annotations

import json
from pathlib import Path
import pytest

from scripts import run_macro_live as live


def test_arguments_are_parsed() -> None:
    args = live.parse_args(
        [
            "--max-tokens",
            "900",
            "--reasoning-effort",
            "low",
            "--k",
            "2",
            "--out",
            "macro.json",
            "--raw",
        ]
    )

    assert args.max_tokens == 900
    assert args.reasoning_effort == "low"
    assert args.k == 2
    assert args.out == Path("macro.json")
    assert args.raw is True


def test_chatopenai_options_are_only_passed_when_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    class SyntheticChatOpenAI:
        def __init__(self, **kwargs: object) -> None:
            calls.append(kwargs)

    monkeypatch.setattr(live, "ChatOpenAI", SyntheticChatOpenAI)

    live.build_groq_model("synthetic-model", "synthetic-secret")
    live.build_groq_model(
        "synthetic-model",
        "synthetic-secret",
        max_tokens=700,
        reasoning_effort="medium",
    )

    assert calls[0] == {
        "model": "synthetic-model",
        "api_key": "synthetic-secret",
        "base_url": live.GROQ_BASE_URL,
        "temperature": 0,
        "max_retries": 0,
    }
    assert calls[1]["max_tokens"] == 700
    assert calls[1]["reasoning_effort"] == "medium"


def test_failure_is_saved_without_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    key = "synthetic-secret-do-not-save"
    output_path = tmp_path / "macro.json"
    monkeypatch.setenv("GROQ_MODEL", "synthetic-model")
    monkeypatch.setenv("GROQ_API_KEY", key)
    monkeypatch.setattr(live, "load_dotenv", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(live, "build_groq_model", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(live, "build_macro_input_for_demo", lambda _k: object())
    monkeypatch.setattr(live, "_messages", lambda *_args: [("system", "synthetic prompt")])

    class SyntheticMacroAgent:
        _template = "synthetic prompt"

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def run(self, _macro_input: object) -> object:
            raise RuntimeError(f"synthetic failure including {key}")

    monkeypatch.setattr(live, "MacroAgent", SyntheticMacroAgent)
    result = live.main(["--out", str(output_path)])

    record = json.loads(output_path.read_text(encoding="utf-8"))
    serialized = output_path.read_text(encoding="utf-8")
    assert result == 1
    assert record["status"] == "failure"
    assert record["error"] == {
        "type": "RuntimeError",
        "message": "synthetic failure including [REDACTED]",
    }
    assert record["model"] == "synthetic-model"
    assert record["k"] == live.MACRO_RETRIEVAL_K
    assert record["estimated_input_chars"] == len("synthetic prompt")
    assert key not in serialized


def test_missing_groq_configuration_is_saved_without_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output_path = tmp_path / "missing-config.json"
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(live, "load_dotenv", lambda *_args, **_kwargs: None)

    result = live.main(["--out", str(output_path)])
    record = json.loads(output_path.read_text(encoding="utf-8"))

    assert result == 1
    assert record["status"] == "failure"
    assert record["error"]["type"] == "ConfigurationError"
    assert "GROQ_MODEL, GROQ_API_KEY" in record["error"]["message"]
