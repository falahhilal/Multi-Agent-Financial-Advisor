"""Load and validate the versioned stock-selection parameters.

Same approach as ``params.py``: ``yaml.BaseLoader`` so every scalar arrives as
a string and is parsed exactly, never through float. No network, no model.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .params import ParamsError, _positive_int, _text

DEFAULT_SELECTION_PARAMS_PATH = (
    Path(__file__).resolve().parent / "params" / "selection_v1.yaml"
)
# Sample volatility needs at least 2 daily returns.
MIN_RETURNS_FLOOR = 2


@dataclass(frozen=True)
class SelectionParams:
    version: str
    source: str
    min_returns: int


def load_selection_params(
    path: Path | str = DEFAULT_SELECTION_PARAMS_PATH,
) -> SelectionParams:
    """Load the selection parameter YAML and validate it; raise ``ParamsError`` if invalid."""
    path = Path(path)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ParamsError(f"cannot read parameter file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ParamsError(f"{path}: document must be a YAML mapping")

    expected = {"version", "source", "min_returns"}
    if set(data) != expected:
        raise ParamsError(f"{path}: keys must be exactly {sorted(expected)}, got {sorted(data)}")

    min_returns = _positive_int(data["min_returns"], f"{path}: min_returns")
    if min_returns < MIN_RETURNS_FLOOR:
        raise ParamsError(
            f"{path}: min_returns must be at least {MIN_RETURNS_FLOOR}, got {min_returns}"
        )
    return SelectionParams(
        version=_text(data["version"], f"{path}: version"),
        source=_text(data["source"], f"{path}: source"),
        min_returns=min_returns,
    )
