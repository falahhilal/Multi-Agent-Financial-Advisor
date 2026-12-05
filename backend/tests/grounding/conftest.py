"""Synthetic passages and helpers for grounding tests. No real data."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

import pytest

from app.schemas.common import RetrievedPassage

FIXTURE = Path(__file__).parent / "fixtures" / "labelled_claims.json"
NOW = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
MODEL = "synthetic-model-v0"


class LabelledClaim(TypedDict):
    id: str
    text: str
    cited: list[str]
    gold_kind: str
    gold_supported: bool
    case: str


def load_fixture() -> tuple[list[RetrievedPassage], list[LabelledClaim]]:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    passages = [RetrievedPassage(**p) for p in raw["passages"]]
    claims: list[LabelledClaim] = raw["claims"]
    return passages, claims


@pytest.fixture()
def passages() -> list[RetrievedPassage]:
    return load_fixture()[0]
