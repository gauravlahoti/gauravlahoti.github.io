"""No runtime code points at a retired GCP project (Atlas fix plan, 2026-12-14).

`adk-deploy-trail` lost billing on 2026-12-07; a "How was this site built?"
turn failed with a 403 there hours before spec 113 moved every model call to
gcp-experiments-490306. This fails if the old project comes back as a value
in any agent's app code. Comments and docstrings that record history are
fine, and so are the dev spikes in dev_scripts/.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

RETIRED = ("adk-deploy-trail",)
AGENTS = Path(__file__).resolve().parents[3]  # agents/


def _docstrings(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def _app_files() -> list[Path]:
    return [p for p in sorted(AGENTS.glob("*/app/**/*.py"))
            if "dev_scripts" not in p.parts and ".venv" not in p.parts]


def test_the_scan_sees_atlas_and_pulse() -> None:
    names = {p.relative_to(AGENTS).parts[0] for p in _app_files()}
    assert {"atlas", "pulse"} <= names


@pytest.mark.parametrize("path", _app_files(), ids=lambda p: str(p.relative_to(AGENTS)))
def test_no_retired_project_in_app_code(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = _docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            for name in RETIRED:
                assert name not in node.value, f"{path.name}:{node.lineno} uses retired project {name}"


def test_other_agent_config_does_not_name_it() -> None:
    for pattern in ("*/Makefile", "*/agents-cli-manifest.yaml", "*/deployment/**/*", "*/.env.example"):
        for p in AGENTS.glob(pattern):
            if p.is_file():
                text = "\n".join(ln for ln in p.read_text(errors="ignore").splitlines() if not ln.lstrip().startswith("#"))
                assert not any(n in text for n in RETIRED), str(p)
