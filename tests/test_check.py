"""Tests for the local check script."""

from __future__ import annotations

import sysconfig
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.check import CHECKS, run

if TYPE_CHECKING:
    import pytest

ROOT = Path(__file__).parents[1]


def test_missing_zizmor_fails_without_stopping(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An environment set up before zizmor was added still gets a summary."""
    monkeypatch.setattr(sysconfig, "get_path", lambda _: str(tmp_path))

    passed, detail = run(CHECKS["Workflow security"])

    assert not passed
    assert "uv sync" in detail


def test_every_module_is_strictly_typed() -> None:
    """No setting or comment may quietly leave out a module or an error."""
    package = ROOT / "custom_components" / "mydolphin_plus"
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    mypy = config["tool"]["mypy"]

    assert mypy["strict"]
    assert mypy["files"] == ["custom_components/mydolphin_plus"]
    assert set(mypy) == {"strict", "files", "explicit_package_bases", "overrides"}
    # Mypy reads these before pyproject.toml
    assert not any((ROOT / name).exists() for name in ("mypy.ini", ".mypy.ini"))
    for path in package.rglob("*.py"):
        assert "# mypy:" not in path.read_text(encoding="utf-8"), path
    for override in mypy["overrides"]:
        # Only for packages that have no type information
        assert set(override) == {"module", "ignore_missing_imports"}
        assert not any(name.startswith("custom") for name in override["module"])
