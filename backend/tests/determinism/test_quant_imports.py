"""Rule 3 / NFR-08: app/quant/ must never reach an LLM client, an agent,
orchestration, retrieval or sentiment code. Mandatory invariant test: never
skip or xfail it.

Parses every module under app/quant/ with ast, then follows imports of other
app.* modules transitively (including the parent packages Python runs on
import) and applies the same forbidden list to every module reached.
"""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

FORBIDDEN = (
    "openai",
    "anthropic",
    "groq",
    "langchain",
    "langgraph",
    "llama_index",
    "litellm",
    "google.generativeai",
    "transformers",
    "chromadb",
    "app.agents",
    "app.orchestration",
    "app.rag",
    "app.sentiment",
)


def _is_forbidden(module: str) -> bool:
    return any(module == bad or module.startswith(bad + ".") for bad in FORBIDDEN)


def _module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path, root: Path) -> list[list[str]]:
    """One entry per imported name, as absolute module names (relative imports
    resolved). ``from x import y`` gives ``["x", "x.y"]``: ``x`` is always
    imported and ``y`` may be a submodule."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = _module_name(path, root).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    found: list[list[str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend([alias.name] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    found.append([module])
                else:
                    found.append([module, f"{module}.{alias.name}"])
    return found


def _resolve(module: str, root: Path) -> list[Path]:
    """Files Python would execute for ``module``: parent packages, then it."""
    files: list[Path] = []
    parts = module.split(".")
    for i in range(1, len(parts) + 1):
        stem = root.joinpath(*parts[:i])
        for candidate in (stem / "__init__.py", stem.with_suffix(".py")):
            if candidate.is_file():
                files.append(candidate)
                break
    return files


def forbidden_imports(root: Path, package: str = "app.quant") -> list[str]:
    """Return ``"<file>: <import>"`` for every forbidden import reachable from
    ``package`` under ``root`` (the directory that contains ``app/``)."""
    start = root.joinpath(*package.split("."))
    queue = sorted(start.rglob("*.py"))
    seen: set[Path] = set()
    violations: list[str] = []
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        for names in _imports(path, root):
            bad = next((name for name in names if _is_forbidden(name)), None)
            if bad is not None:
                violations.append(f"{path.relative_to(root).as_posix()}: {bad}")
                continue
            for name in names:
                if name == "app" or name.startswith("app."):
                    queue.extend(p for p in _resolve(name, root) if p not in seen)
    return sorted(set(violations))


def test_quant_reaches_no_llm_agent_or_retrieval_code() -> None:
    assert (BACKEND / "app" / "quant" / "__init__.py").is_file()
    assert forbidden_imports(BACKEND) == []


def test_checker_catches_a_direct_forbidden_import(tmp_path: Path) -> None:
    quant = tmp_path / "app" / "quant"
    quant.mkdir(parents=True)
    (tmp_path / "app" / "__init__.py").write_text("", encoding="utf-8")
    (quant / "__init__.py").write_text("", encoding="utf-8")
    (quant / "bad.py").write_text("import openai\n", encoding="utf-8")

    assert forbidden_imports(tmp_path) == ["app/quant/bad.py: openai"]


def test_checker_follows_app_imports_transitively(tmp_path: Path) -> None:
    app = tmp_path / "app"
    (app / "quant").mkdir(parents=True)
    (app / "helpers").mkdir()
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "quant" / "__init__.py").write_text("", encoding="utf-8")
    (app / "quant" / "weights.py").write_text(
        "from ..helpers import text\n", encoding="utf-8"
    )
    (app / "helpers" / "__init__.py").write_text("", encoding="utf-8")
    (app / "helpers" / "text.py").write_text(
        "from langchain.schema import Document\n", encoding="utf-8"
    )

    assert forbidden_imports(tmp_path) == ["app/helpers/text.py: langchain.schema"]
