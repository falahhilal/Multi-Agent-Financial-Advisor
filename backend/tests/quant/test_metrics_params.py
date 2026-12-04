from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.params import ParamsError, load_metrics_params  # noqa: E402  (needs the sys.path line above)

VALID = """\
version: test_v1
source: "test"
trading_days_per_year: 245
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "metrics.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_committed_params_load() -> None:
    params = load_metrics_params()

    assert params.version == "metrics_v1"
    assert params.source == "v1 default, author judgment"
    assert params.trading_days_per_year == 245
    assert type(params.trading_days_per_year) is int


def test_params_are_immutable() -> None:
    params = load_metrics_params()

    with pytest.raises(FrozenInstanceError):
        params.trading_days_per_year = 252  # type: ignore[misc]


def test_valid_file_loads(tmp_path: Path) -> None:
    params = load_metrics_params(_write(tmp_path, VALID))

    assert params.version == "test_v1"
    assert params.trading_days_per_year == 245


@pytest.mark.parametrize(
    "value",
    ["0", "-1", "245.5", "245.0", "2.45e2", "abc", "''", "+245", "[245]"],
)
def test_non_positive_integer_raises(tmp_path: Path, value: str) -> None:
    path = _write(tmp_path, VALID.replace("245", value))

    with pytest.raises(ParamsError, match="positive integer"):
        load_metrics_params(path)


def test_empty_version_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID.replace("version: test_v1", "version: ''"))

    with pytest.raises(ParamsError, match="non-empty"):
        load_metrics_params(path)


def test_unknown_key_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID + "extra: 1\n")

    with pytest.raises(ParamsError, match="keys must be exactly"):
        load_metrics_params(path)


def test_missing_key_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID.replace("trading_days_per_year: 245\n", ""))

    with pytest.raises(ParamsError, match="keys must be exactly"):
        load_metrics_params(path)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ParamsError, match="cannot read"):
        load_metrics_params(tmp_path / "absent.yaml")
