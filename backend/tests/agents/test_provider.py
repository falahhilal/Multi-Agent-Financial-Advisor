from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace

import pytest

from app.agents import provider


class ScriptedRunnable:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    def invoke(self, messages: Sequence[tuple[str, str]]) -> object:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _ResponseError(Exception):
    def __init__(self, message: str, status: int, headers: dict[str, str]) -> None:
        super().__init__(message)
        self.response = SimpleNamespace(status_code=status, headers=headers)


def test_transient_429_retries_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(provider.time, "sleep", waits.append)
    runnable = ScriptedRunnable([
        _ResponseError("rate limit reached: tokens per minute", 429, {"retry-after": "2"}),
        {"ok": True},
    ])

    assert provider.invoke_provider(runnable, []) == {"ok": True}
    assert runnable.calls == 2
    assert waits == [2.0]


@pytest.mark.parametrize(
    "error",
    [
        _ResponseError("request too large", 413, {}),
        _ResponseError("daily token limit exceeded", 429, {"retry-after": "1"}),
        RuntimeError("connection failed"),
    ],
)
def test_non_retryable_provider_errors_surface_once(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(provider.time, "sleep", waits.append)
    runnable = ScriptedRunnable([error])

    with pytest.raises(type(error)):
        provider.invoke_provider(runnable, [])
    assert runnable.calls == 1
    assert waits == []
