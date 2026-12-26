"""Tests for the text users read."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

INTEGRATION = Path(__file__).parents[1] / "custom_components" / "mydolphin_plus"
FILES = [INTEGRATION / "strings.json", *sorted(INTEGRATION.glob("translations/*.json"))]


def _words(node: Any) -> Iterator[str]:
    """Yield every word in a translation file."""
    if isinstance(node, dict):
        for value in node.values():
            yield from _words(value)
    else:
        yield from node.split()


def _is_garbled(word: str) -> bool:
    """Return whether UTF-8 text was read as Windows-1252, as in "doesnâ€™t"."""
    if word.isascii():
        return False

    try:
        word.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return False

    return True


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_text_is_not_garbled(path: Path) -> None:
    """Apostrophes and accents are the characters they should be."""
    words = _words(json.loads(path.read_text(encoding="utf-8")))

    assert [word for word in words if _is_garbled(word)] == []
