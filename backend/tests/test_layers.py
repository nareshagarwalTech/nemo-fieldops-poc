"""Import rules of the platform: core never imports a pack or an app module, and packs never import each other."""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
    return found


def test_core_imports_nothing_above_it() -> None:
    above = ("packs", "app", "agent", "tools", "serve", "demo")
    bad = {
        str(p.relative_to(BACKEND)): sorted(m for m in _imports(p) if m.split(".")[0] in above)
        for p in sorted((BACKEND / "core").rglob("*.py"))
    }
    assert {k: v for k, v in bad.items() if v} == {}


def test_packs_do_not_import_each_other() -> None:
    bad = {}
    for p in sorted((BACKEND / "packs").rglob("*.py")):
        own = p.relative_to(BACKEND / "packs").parts[0]
        others = [m for m in _imports(p) if m.startswith("packs.") and m.split(".")[1] != own]
        if others:
            bad[str(p.relative_to(BACKEND))] = others
    assert bad == {}
