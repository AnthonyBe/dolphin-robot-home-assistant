"""Tests for the local check script."""

from __future__ import annotations

import sysconfig
from typing import TYPE_CHECKING

from scripts.check import CHECKS, run

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_missing_zizmor_fails_without_stopping(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An environment set up before zizmor was added still gets a summary."""
    monkeypatch.setattr(sysconfig, "get_path", lambda _: str(tmp_path))

    passed, detail = run(CHECKS["Workflow security"])

    assert not passed
    assert "uv sync" in detail
