"""Load and validate the versioned allocation and metrics parameters.

The YAML is read with ``yaml.BaseLoader`` so every scalar arrives as a string
and becomes a ``Decimal`` directly, never passing through float. No network,
no model.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

DEFAULT_PARAMS_PATH = Path(__file__).resolve().parent / "params" / "allocation_v1.yaml"
DEFAULT_METRICS_PARAMS_PATH = Path(__file__).resolve().parent / "params" / "metrics_v1.yaml"
OVERALL_STANCES = ("reduce", "hold", "increase")


class ParamsError(ValueError):
    """The parameter file is missing, malformed or out of range."""


@dataclass(frozen=True)
class AllocationParams:
    version: str
    source: str
    equity_use: Mapping[str, Decimal]  # read-only; keys are OVERALL_STANCES
    sector_tilt: Decimal


def load_allocation_params(path: Path | str = DEFAULT_PARAMS_PATH) -> AllocationParams:
    """Load the parameter YAML and validate it; raise ``ParamsError`` if invalid."""
    path = Path(path)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ParamsError(f"cannot read parameter file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ParamsError(f"{path}: document must be a YAML mapping")

    expected = {"version", "source", "equity_use", "sector_tilt"}
    if set(data) != expected:
        raise ParamsError(f"{path}: keys must be exactly {sorted(expected)}, got {sorted(data)}")

    version = _text(data["version"], f"{path}: version")
    source = _text(data["source"], f"{path}: source")

    raw_use = data["equity_use"]
    if not isinstance(raw_use, dict) or set(raw_use) != set(OVERALL_STANCES):
        raise ParamsError(f"{path}: equity_use must have exactly the keys {list(OVERALL_STANCES)}")
    equity_use = {
        stance: _unit(raw_use[stance], f"{path}: equity_use.{stance}")
        for stance in OVERALL_STANCES
    }
    if not equity_use["reduce"] <= equity_use["hold"] <= equity_use["increase"]:
        raise ParamsError(f"{path}: equity_use must satisfy reduce <= hold <= increase")

    sector_tilt = _unit(data["sector_tilt"], f"{path}: sector_tilt")

    return AllocationParams(
        version=version,
        source=source,
        equity_use=MappingProxyType(equity_use),
        sector_tilt=sector_tilt,
    )


@dataclass(frozen=True)
class MetricsParams:
    version: str
    source: str
    trading_days_per_year: int


def load_metrics_params(path: Path | str = DEFAULT_METRICS_PARAMS_PATH) -> MetricsParams:
    """Load the metrics parameter YAML and validate it; raise ``ParamsError`` if invalid."""
    path = Path(path)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ParamsError(f"cannot read parameter file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ParamsError(f"{path}: document must be a YAML mapping")

    expected = {"version", "source", "trading_days_per_year"}
    if set(data) != expected:
        raise ParamsError(f"{path}: keys must be exactly {sorted(expected)}, got {sorted(data)}")

    return MetricsParams(
        version=_text(data["version"], f"{path}: version"),
        source=_text(data["source"], f"{path}: source"),
        trading_days_per_year=_positive_int(
            data["trading_days_per_year"], f"{path}: trading_days_per_year"
        ),
    )


def _positive_int(value: Any, where: str) -> int:
    """A whole number above 0, written with digits only (no sign, point or exponent)."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        raise ParamsError(f"{where} must be a positive integer, got {value!r}")
    number = Decimal(value)
    if number <= 0:
        raise ParamsError(f"{where} must be a positive integer, got {value}")
    return int(number)


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ParamsError(f"{where} must be a non-empty string")
    return value


def _unit(value: Any, where: str) -> Decimal:
    """A decimal number in 0..1 inclusive."""
    if not isinstance(value, str):
        raise ParamsError(f"{where} must be a number")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ParamsError(f"{where} must be a number, got {value!r}") from exc
    if not number.is_finite() or not Decimal(0) <= number <= Decimal(1):
        raise ParamsError(f"{where} must be between 0 and 1, got {value}")
    return number
