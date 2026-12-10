"""Enforce the dependency direction described in docs/architecture.md.

The adapter layer is the only place allowed to import FlyGym / MuJoCo /
rendering libraries. Core, controllers, steering, metrics, records, and
viewers must stay backend-agnostic. Dependencies point downward: adapters
may import ``core`` (and themselves) but never ``controllers`` / ``steering``
/ ``viewers``; the composition root (core/build.py) is the one file in
``core`` allowed to reach into adapters.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "multifly"

BANNED_ROOTS = {
    "flygym",
    "mujoco",
    "dm_control",
    "gymnasium",
    "matplotlib",
    "torch",
}

BACKEND_AGNOSTIC_DIRS = [
    "core",
    "controllers",
    "steering",
    "metrics",
    "records",
    "viewers",
]


def _package_parts(path: Path) -> tuple[str, ...]:
    return path.relative_to(PACKAGE_ROOT).parts[:-1]


def _resolve_import(node: ast.ImportFrom, package_parts: tuple[str, ...]) -> str | None:
    if node.level == 0:
        return node.module
    keep = len(package_parts) - (node.level - 1)
    if keep < 0:
        return None
    base = list(package_parts[:keep])
    if node.module:
        base.extend(node.module.split("."))
    return ".".join(base)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package_parts = _package_parts(path)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            resolved = _resolve_import(node, package_parts)
            if resolved:
                found.add(resolved)
    return found


def _python_files(directory: str) -> list[Path]:
    root = PACKAGE_ROOT / directory
    if not root.exists():
        return []
    return sorted(root.rglob("*.py"))


@pytest.mark.parametrize("directory", BACKEND_AGNOSTIC_DIRS)
def test_backend_agnostic_layers_do_not_import_heavy_libraries(directory: str) -> None:
    for path in _python_files(directory):
        for module in _imports(path):
            assert module.split(".")[0] not in BANNED_ROOTS, (
                f"{path.relative_to(PACKAGE_ROOT)} imports {module}; "
                "move backend code into multifly/adapters/"
            )


def test_core_does_not_import_adapters_except_composition_root() -> None:
    for path in _python_files("core"):
        if path.name == "build.py":
            continue
        for module in _imports(path):
            assert module != "multifly.adapters" and not module.startswith("multifly.adapters."), (
                f"{path.relative_to(PACKAGE_ROOT)} imports {module}"
            )


@pytest.mark.parametrize("directory", ["controllers", "steering", "metrics", "records", "viewers"])
def test_non_core_layers_do_not_import_adapters(directory: str) -> None:
    for path in _python_files(directory):
        for module in _imports(path):
            assert module != "multifly.adapters" and not module.startswith("multifly.adapters."), (
                f"{path.relative_to(PACKAGE_ROOT)} imports {module}"
            )


def test_adapters_only_import_core_or_adapters() -> None:
    # Dependencies point downward: an adapter must not import a controller,
    # steering policy, viewer or CLI module. GaitCycle lives in core/gait.py
    # so adapters/gait.py does not have to import controllers/straight_walk.
    allowed = ("multifly.core", "multifly.adapters")
    for path in _python_files("adapters"):
        for module in _imports(path):
            if module.startswith("multifly."):
                assert module.startswith(allowed), (
                    f"{path.relative_to(PACKAGE_ROOT)} imports {module}; "
                    "adapters may only depend on core and other adapters"
                )


def test_adapters_may_import_backend_libraries() -> None:
    # Guard against the test silently passing because there is no adapter yet.
    adapters = _python_files("adapters")
    assert adapters, "multifly/adapters/ is missing"
