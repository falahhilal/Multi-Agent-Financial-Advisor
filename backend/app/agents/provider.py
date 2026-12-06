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
_MAX_RETRIES = 2
_MAX_RETRY_AFTER = 60.0


def _status_code(error: Exception) -> int | None:
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(error, "status_code", None)
    return status if isinstance(status, int) else None


def _retry_delay(error: Exception, retry_index: int) -> float | None:
    """Return bounded delay for transient 429s; None means surface the error."""
    if _status_code(error) != 429:
        return None
    detail = str(error).lower()
    # Daily token exhaustion cannot recover with a short retry.
    if any(term in detail for term in ("per day", "daily token", "tpd", "tokens per day")):
        return None
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {}) or {}
    retry_after = next(
        (
            value
            for key, value in headers.items()
            if str(key).lower()
            in {
                "retry-after",
                "x-ratelimit-reset-tokens",
                "x-ratelimit-reset-requests",
            }
        ),
        None,
    )
    if retry_after is not None:
        try:
            match = re.fullmatch(
                r"\s*(\d+(?:\.\d+)?)\s*(?:s|sec|seconds)?\s*",
                str(retry_after),
                re.I,
            )
            delay = float(match.group(1)) if match else float(retry_after)
        except (TypeError, ValueError):
            delay = 1.0 * (2**retry_index)
    else:
        delay = 1.0 * (2**retry_index)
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
