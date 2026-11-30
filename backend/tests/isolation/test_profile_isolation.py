"""Rule 1: only onboarding and the Risk Profiler may import the investor's
answers. Mandatory invariant test: never skip or xfail it.

Walks every module under app/ and fails if one outside ALLOWED imports a
profile model (the questionnaire, the profiler input or a holding) or does a
star import from the schemas package, which would pull them in unseen.
"""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"

PROFILE_MODELS = {"InvestorQuestionnaire", "RiskProfilerInput", "ExistingHolding"}
ALLOWED = {
    "schemas/risk_profiler.py",  # defines them
    "schemas/__init__.py",  # re-exports the package
    "agents/risk_profiler.py",  # the only agent that reads them
    "orchestration/investor.py",  # onboarding: seals answers into the run
    "api/v1/onboarding.py",  # planned onboarding endpoint
}


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            from_schemas = "schemas" in module.split(".") or (
                node.level > 0 and path.parent.name == "schemas"
            )
            for alias in node.names:
                if alias.name in PROFILE_MODELS:
                    found.append(f"imports {alias.name} (line {node.lineno})")
                if alias.name == "*" and from_schemas:
                    found.append(f"star import from {module} (line {node.lineno})")
                if alias.name == "risk_profiler" and from_schemas:
                    found.append(f"imports schemas.risk_profiler (line {node.lineno})")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.endswith("schemas.risk_profiler"):
                    found.append(f"imports {alias.name} (line {node.lineno})")
    return found


def test_only_profiler_and_onboarding_import_profile_models() -> None:
    files = sorted(APP.rglob("*.py"))
    assert files, "app/ not found"
    bad = {
        rel: v
        for f in files
        if (rel := f.relative_to(APP).as_posix()) not in ALLOWED
        and (v := _violations(f))
    }
    assert not bad, f"profile models imported outside the Risk Profiler: {bad}"


def test_checker_catches_a_leak(tmp_path: Path) -> None:
    leak = tmp_path / "macro.py"
    leak.write_text(
        "from app.schemas import InvestorQuestionnaire\n"
        "from app.schemas import *\n"
        "import app.schemas.risk_profiler\n"
    )
    assert len(_violations(leak)) == 3
