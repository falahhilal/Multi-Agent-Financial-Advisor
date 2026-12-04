from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from app.quant.params import ParamsError, load_allocation_params  # noqa: E402  (needs the sys.path line above)

VALID = """\
version: test_v1
source: "test"
equity_use: {reduce: 0.50, hold: 0.75, increase: 1.00}
sector_tilt: 0.5
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "params.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_committed_params_load_as_exact_decimals() -> None:
    params = load_allocation_params()

    assert params.version == "allocation_v1"
    assert params.source == "v1 default, author judgment, not from a source or experiment"
    assert dict(params.equity_use) == {
        "reduce": Decimal("0.50"),
        "hold": Decimal("0.75"),
        "increase": Decimal("1.00"),
    }
    assert params.sector_tilt == Decimal("0.5")
    assert all(type(v) is Decimal for v in params.equity_use.values())


def test_params_are_immutable() -> None:
    params = load_allocation_params()

    with pytest.raises(FrozenInstanceError):
        params.sector_tilt = Decimal("0.9")  # type: ignore[misc]
    with pytest.raises(TypeError):
        params.equity_use["hold"] = Decimal("1")  # type: ignore[index]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("sector_tilt: 0.5", "sector_tilt: 1.5", "between 0 and 1"),
        ("sector_tilt: 0.5", "sector_tilt: -0.1", "between 0 and 1"),
        ("hold: 0.75", "hold: 1.2", "between 0 and 1"),
        ("hold: 0.75", "hold: abc", "must be a number"),
        ("hold: 0.75", "hold: 0.40", "reduce <= hold <= increase"),
        ("increase: 1.00", "more: 1.00", "exactly the keys"),
        ("version: test_v1", "version: ''", "non-empty"),
    ],
)
def test_invalid_params_raise(tmp_path: Path, old: str, new: str, message: str) -> None:
    path = _write(tmp_path, VALID.replace(old, new))

    with pytest.raises(ParamsError, match=message):
        load_allocation_params(path)


def test_unknown_key_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID + "extra: 1\n")

    with pytest.raises(ParamsError, match="keys must be exactly"):
        load_allocation_params(path)
