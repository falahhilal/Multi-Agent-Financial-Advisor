"""Import-graph invariants for app/grounding. Never skip or xfail.

* app.grounding imports only the standard library, pydantic, itself, and
  the allow-listed schema modules app.schemas.common and app.schemas.macro.
  So it reaches no agent, orchestration, quant or retrieval code, no LLM
  client, and no investor schema.
* app.grounding source names no investor model or field.
* Nothing in app.quant imports app.grounding.

Direct imports are checked with ast. Caveat: importing app.schemas.common
executes app/schemas/__init__.py, which re-exports every schema module; that
package-level re-export is outside this package and is not followed here.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
GROUNDING = BACKEND / "app" / "grounding"
QUANT = BACKEND / "app" / "quant"

ALLOWED_THIRD_PARTY = ("pydantic",)
ALLOWED_APP = ("app.grounding", "app.schemas.common", "app.schemas.macro")
FORBIDDEN_TEXT = re.compile(
    r"InvestorProfile|RiskConstraints|RiskProfiler|questionnaire|max_equity_pct|"
    r"min_liquidity_pct|behavioral_flags|risk_level|time_horizon",
    re.IGNORECASE,
)


def _imports(path: Path, root: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = list(path.relative_to(root).with_suffix("").parts)[:-1]
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                names.append(".".join(base + ([node.module] if node.module else [])))
            else:
                names.append(node.module or "")
    return names


def _under(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def grounding_violations(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted((root / "app" / "grounding").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        for match in FORBIDDEN_TEXT.finditer(path.read_text(encoding="utf-8")):
            found.append(f"{rel}: mentions {match.group(0)!r}")
        for name in _imports(path, root):
            top = name.split(".")[0]
            if name == "app" or name.startswith("app."):
                ok = _under(name, ALLOWED_APP)
            elif top == "__future__" or top in sys.stdlib_module_names:
                ok = True
            else:
                ok = _under(name, ALLOWED_THIRD_PARTY)
            if not ok:
                found.append(f"{rel}: imports {name}")
    return found


def quant_imports_of_grounding(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted((root / "app" / "quant").rglob("*.py")):
        for name in _imports(path, root):
            if _under(name, ("app.grounding",)):
                found.append(f"{path.relative_to(root).as_posix()}: imports {name}")
    return found


def test_grounding_imports_only_allowed_modules() -> None:
    assert (GROUNDING / "__init__.py").is_file()
    assert grounding_violations(BACKEND) == []


def test_quant_does_not_import_grounding() -> None:
    assert (QUANT / "__init__.py").is_file()
    assert quant_imports_of_grounding(BACKEND) == []


def test_checker_catches_bad_imports(tmp_path: Path) -> None:
    g = tmp_path / "app" / "grounding"
    q = tmp_path / "app" / "quant"
    g.mkdir(parents=True)
    q.mkdir(parents=True)
    (g / "a.py").write_text("import openai\n", encoding="utf-8")
    (g / "b.py").write_text("from ..agents import macro\n", encoding="utf-8")
    (g / "c.py").write_text("from app.schemas.risk_profiler import X\n", encoding="utf-8")
    (g / "d.py").write_text("from app.quant import weights\n", encoding="utf-8")
    (g / "e.py").write_text("x = 'max_equity_pct'\n", encoding="utf-8")
    (g / "f.py").write_text("import re\nfrom pydantic import BaseModel\n"
                            "from app.schemas.common import RetrievedPassage\n"
                            "from .models import AgentText\n", encoding="utf-8")
    (q / "bad.py").write_text("from ..grounding import enforce\n", encoding="utf-8")

    found = grounding_violations(tmp_path)
    assert "app/grounding/a.py: imports openai" in found
    assert "app/grounding/b.py: imports app.agents" in found
    assert "app/grounding/c.py: imports app.schemas.risk_profiler" in found
    assert "app/grounding/d.py: imports app.quant" in found
    assert "app/grounding/e.py: mentions 'max_equity_pct'" in found
    assert not any(v.startswith("app/grounding/f.py") for v in found)
    assert quant_imports_of_grounding(tmp_path) == ["app/quant/bad.py: imports app.grounding"]
