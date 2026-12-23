"""Enforce the standards in CONTRIBUTING.md that can be read from the source."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "custom_components" / "mydolphin_plus"
MODULES = sorted(PACKAGE.rglob("*.py"))
FORBIDDEN = {
    r"\bClientSession\(": "get the web session from Home Assistant's helpers",
    r"hass\.data\b": "keep runtime state in entry.runtime_data",
    r"(?<!native_)(?<!suggested_)\bunit_of_measurement\s*[=(]": (
        "use native_unit_of_measurement"
    ),
}
# tests/api_test.py runs the API client by hand, without Home Assistant
ALLOWED = {"rest_api.py": "get the web session from Home Assistant's helpers"}
# The clients, and the login flow that hands them Home Assistant's web session
MAY_USE_NETWORK = {"aws_client.py", "flow_manager.py", "rest_api.py"}
NETWORK = {
    "aiohttp",
    "aiohttp_client",
    "awscrt",
    "awsiot",
    "httpx",
    "httpx2",
    "httpx_client",
    "requests",
    "socket",
    "urllib",
    "websockets",
}


def _imported(source: str) -> set[str]:
    """Return every part of every imported name, however the import is laid out."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names += [alias.name for alias in node.names]
            names.append(getattr(node, "module", None) or "")
    return {part for name in names for part in name.split(".")}


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_uses_current_patterns(path: Path) -> None:
    """The integration uses Home Assistant's current patterns."""
    source = path.read_text("utf-8")
    found = [
        why
        for pattern, why in FORBIDDEN.items()
        if re.search(pattern, source) and ALLOWED.get(path.name) != why
    ]
    assert found == []


@pytest.mark.parametrize(
    "path",
    [path for path in MODULES if path.name not in MAY_USE_NETWORK],
    ids=lambda path: path.name,
)
def test_only_the_clients_use_the_network(path: Path) -> None:
    """Entities and other modules go through the clients."""
    assert not NETWORK & _imported(path.read_text("utf-8"))
