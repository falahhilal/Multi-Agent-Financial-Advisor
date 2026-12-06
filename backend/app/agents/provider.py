"""Shared, bounded access to the account-wide chat-model rate limit."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Sequence
from typing import Protocol


class Runnable(Protocol):
    def invoke(self, messages: Sequence[tuple[str, str]]) -> object: ...


# A process-wide gate covers all Groq agents and overlapping API runs.
_PROVIDER_LOCK = threading.Lock()
_MAX_RETRIES = 4
_MAX_RETRY_AFTER = 60.0
_RETRY_MARGIN = 0.5

_MESSAGE_WAIT = re.compile(
    r"try again in\s+(?:(\d+)m)?\s*(\d+(?:\.\d+)?)(ms|s)", re.I
)


def _status_code(error: Exception) -> int | None:
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(error, "status_code", None)
    return status if isinstance(status, int) else None


def _wait_from_message(detail: str) -> float | None:
    """Read 'try again in 2.94s', '1m2.5s' or '850ms' from the error text."""
    match = _MESSAGE_WAIT.search(detail)
    if not match:
        return None
    minutes, amount, unit = match.groups()
    seconds = float(amount) / (1000 if unit.lower() == "ms" else 1)
    return seconds + (60 * int(minutes) if minutes else 0)


def _retry_delay(error: Exception, retry_index: int) -> float | None:
    """Return bounded delay for transient 429s; None means surface the error."""
    if _status_code(error) != 429:
        return None
    detail = str(error).lower()
    # Daily token exhaustion cannot recover with a short retry.
    if any(term in detail for term in ("per day", "daily token", "tpd", "tokens per day")):
        return None

    delay = _wait_from_message(detail)
    if delay is None:
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", {}) or {}
        retry_after = headers.get("retry-after") if hasattr(headers, "get") else None
        try:
            delay = float(retry_after) if retry_after is not None else None
        except (TypeError, ValueError):
            delay = None
    if delay is None:
        delay = 5.0 * (retry_index + 1)

    delay += _RETRY_MARGIN
    return delay if 0 <= delay <= _MAX_RETRY_AFTER else None


def invoke_provider(runnable: Runnable, messages: Sequence[tuple[str, str]]) -> object:
    """Serialize provider calls and retry transient 429 responses at most twice."""
    with _PROVIDER_LOCK:
        for attempt in range(_MAX_RETRIES + 1):
            try:
                return runnable.invoke(messages)
            except Exception as exc:
                delay = _retry_delay(exc, attempt)
                if delay is None or attempt == _MAX_RETRIES:
                    raise
                time.sleep(delay)
    raise RuntimeError("unreachable provider retry state")
