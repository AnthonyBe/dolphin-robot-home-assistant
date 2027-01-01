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


def test_modules_without_strict_typing_are_named_one_by_one() -> None:
    """A wildcard would let new files through, and old names would pile up."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    for override in config["tool"]["mypy"]["overrides"]:
        for module in override["module"]:
            path = ROOT.joinpath(*module.split("."))

            assert path.with_suffix(".py").is_file() or (
                path.is_dir() and (path / "__init__.py").stat().st_size > 0
            ), f"{module} is not a module"
