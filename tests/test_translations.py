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
        # Not split(), which also breaks on the no-break space in a garbled "à"
        yield from node.replace("\n", " ").split(" ")


def _as_byte(char: str) -> bytes:
    """Return the byte that Windows-1252 shows as this character."""
    try:
        return char.encode("cp1252")
    except UnicodeEncodeError:
        # The five bytes Windows-1252 leaves undefined
        return char.encode("latin-1")


def _is_garbled(word: str) -> bool:
    """Return whether UTF-8 text was read as Windows-1252, as in "doesnâ€™t"."""
    if word.isascii():
        return False

    try:
        b"".join(_as_byte(char) for char in word).decode("utf-8")
    except UnicodeError:
        return False

    return True


@pytest.mark.parametrize(
    ("word", "garbled"),
    [
        ("doesn\u2019t", False),
        ("déjà", False),
        ("Modalità", False),
        ("doesn\u00e2\u20ac\u2122t", True),
        ("d\u00c3\u00a9j\u00c3\u00a0", True),
        ("Modalit\u00c3\u00a0", True),
        ("\u00e2\u20ac\u009d", True),
    ],
)
def test_garbled_words_are_found(word: str, garbled: bool) -> None:  # noqa: FBT001
    """Correct accents and apostrophes pass, and garbled ones don't."""
    assert [_is_garbled(each) for each in _words(word)] == [garbled]


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_text_is_not_garbled(path: Path) -> None:
    """Apostrophes and accents are the characters they should be."""
    words = _words(json.loads(path.read_text(encoding="utf-8")))

    assert [word for word in words if _is_garbled(word)] == []
