"""El dominio es puro: solo depende de la librería estándar, numpy y de sí mismo."""

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import domain

DOMAIN_FILES = sorted(Path(domain.__path__[0]).rglob("*.py"))


def imported_modules(source: str) -> Iterator[str]:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level + (node.module or "")
            yield from (f"{prefix}.{alias.name}" for alias in node.names)


def is_allowed(module: str) -> bool:
    root = module.partition(".")[0]
    return root == "numpy" or root in sys.stdlib_module_names or module.startswith("app.domain.")


def test_there_are_domain_files() -> None:
    assert {"models.py", "patterns.py", "zones.py", "backtest.py"} <= {path.name for path in DOMAIN_FILES}


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=lambda path: path.name)
def test_domain_only_imports_stdlib_numpy_and_itself(path: Path) -> None:
    assert [name for name in imported_modules(path.read_text(encoding="utf-8")) if not is_allowed(name)] == []


@pytest.mark.parametrize(
    "source", ["import fastapi", "from app.core.config import Settings", "from app import core", "from .. import core"]
)
def test_other_imports_are_detected(source: str) -> None:
    assert not all(map(is_allowed, imported_modules(source)))
