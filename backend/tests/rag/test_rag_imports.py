"""Rule 1 for app/rag: nothing in the retrieval package may import agent,
orchestration or investor modules, name an investor model or field, or reach
an LLM client. Embedding model names live only in their provider file.
Invariant test: never skip or xfail it.

Direct imports are checked with ast. Note: importing ``app.schemas.common``
executes ``app/schemas/__init__.py``; that package-level re-export is outside
this package and is not followed here.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
RAG = BACKEND / "app" / "rag"

FORBIDDEN_MODULES = (
    "app.agents",
    "app.orchestration",
    "app.schemas.risk_profiler",
    "openai",
    "anthropic",
    "langchain",
    "langgraph",
)
ALLOWED_SCHEMA_MODULES = ("app.schemas.common",)
FORBIDDEN_TEXT = re.compile(
    r"profile|constraint|questionnaire|max_equity_pct|min_liquidity_pct|"
    r"behavioral_flags|risk_level|time_horizon|capital",
    re.IGNORECASE,
)


def _package(path: Path, root: Path) -> list[str]:
    """Package a file's relative imports resolve against."""
    return list(path.relative_to(root).with_suffix("").parts)[:-1]


def _bad(module: str) -> bool:
    if any(module == m or module.startswith(m + ".") for m in FORBIDDEN_MODULES):
        return True
    if module == "app.schemas" or module.startswith("app.schemas."):
        return not any(
            module == ok or module.startswith(ok + ".") for ok in ALLOWED_SCHEMA_MODULES
        )
    return False


def violations(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted((root / "app" / "rag").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        for match in FORBIDDEN_TEXT.finditer(source):
            found.append(f"{rel}: mentions {match.group(0)!r}")
        package = _package(path, root)
        for node in ast.walk(ast.parse(source, filename=rel)):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package[: len(package) - (node.level - 1)]
                    module = ".".join(base + ([node.module] if node.module else []))
                else:
                    module = node.module or ""
                names = [module] + [f"{module}.{a.name}" for a in node.names]
            else:
                continue
            for name in names:
                if _bad(name):
                    found.append(f"{rel}: imports {name}")
                    break
    return found


def test_rag_imports_no_agent_orchestration_investor_or_llm_code() -> None:
    assert (RAG / "__init__.py").is_file()
    assert violations(BACKEND) == []


def test_checker_catches_bad_imports_and_mentions(tmp_path: Path) -> None:
    rag = tmp_path / "app" / "rag"
    rag.mkdir(parents=True)
    (tmp_path / "app" / "__init__.py").write_text("", encoding="utf-8")
    (rag / "__init__.py").write_text("", encoding="utf-8")
    (rag / "a.py").write_text("from app.agents import macro\n", encoding="utf-8")
    (rag / "b.py").write_text("from ..schemas import RiskConstraints\n", encoding="utf-8")
    (rag / "c.py").write_text("x = 'max_equity_pct'\n", encoding="utf-8")
    (rag / "d.py").write_text("from app.schemas.common import SourceCitation\n",
                              encoding="utf-8")

    found = violations(tmp_path)
    assert "app/rag/a.py: imports app.agents" in found
    assert "app/rag/b.py: imports app.schemas" in found
    assert any(v.startswith("app/rag/b.py: mentions") for v in found)
    assert "app/rag/c.py: mentions 'max_equity_pct'" in found
    assert not any(v.startswith("app/rag/d.py") for v in found)


def test_embedding_model_names_live_only_in_their_provider_file() -> None:
    from app.rag.embeddings import finbert, sentence

    owners = {
        sentence.MODEL_NAME: RAG / "embeddings" / "sentence.py",
        finbert.MODEL_NAME: RAG / "embeddings" / "finbert.py",
    }
    for model_name, owner in owners.items():
        holders = [
            p for p in (BACKEND / "app").rglob("*.py")
            if model_name in p.read_text(encoding="utf-8")
        ]
        assert holders == [owner], f"{model_name} appears in {holders}"


def test_provider_modules_import_without_loading_a_model() -> None:
    from app.rag.embeddings.finbert import FinBertProvider
    from app.rag.embeddings.sentence import SentenceTransformerProvider

    assert FinBertProvider().name.startswith("finbert-meanpool:")
    assert SentenceTransformerProvider().name.startswith("sentence-transformers:")
