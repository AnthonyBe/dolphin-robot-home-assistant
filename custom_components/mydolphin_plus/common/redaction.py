"""Hide what identifies the user or their robot in logs and diagnostics."""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data

from .consts import (
    DATA_SECTION_DYNAMIC,
    DYNAMIC_CONTENT,
    DYNAMIC_TYPE,
    TO_REDACT,
)


def redact_data(
    value: Any, identifiers: Iterable[str | None], network_name: str | None = None
) -> Any:
    """
    Return data that is safe to share, with its structure kept.

    Users attach diagnostics and logs to public issues. Some values have no key
    that says what they are, so identifiers are hidden wherever they are. The
    network name only is where it's the whole value, as it can be a common word.
    """
    return _redact_values(
        async_redact_data(value, TO_REDACT), _pattern(identifiers), network_name
    )


def redact(
    value: Any, identifiers: Iterable[str | None], network_name: str | None = None
) -> str:
    """Return a value as text that is safe to log."""
    known = tuple(identifiers)
    text = str(redact_data(value, known, network_name))
    pattern = _pattern(known)

    # Again on the text, for identifiers in keys and in numbers
    return pattern.sub(REDACTED, text) if pattern else text


def _pattern(identifiers: Iterable[str | None]) -> re.Pattern[str] | None:
    # The longest first, in case one identifier starts with another
    known = sorted((str(item) for item in identifiers if item), key=len, reverse=True)
    if not known:
        return None

    return re.compile("|".join(re.escape(item) for item in known), re.IGNORECASE)


def _redact_values(
    value: Any, pattern: re.Pattern[str] | None, network_name: str | None
) -> Any:
    if isinstance(value, str):
        if network_name and value == network_name:
            return REDACTED
        return pattern.sub(REDACTED, value) if pattern else value

    if isinstance(value, Mapping):
        value = _hide_unlabelled_lists(value)
        return {
            key: _redact_values(item, pattern, network_name)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_redact_values(item, pattern, network_name) for item in value]

    return value


def _hide_unlabelled_lists(value: Mapping[Any, Any]) -> dict[Any, Any]:
    """
    Hide a dynamic message's content if it's a plain list.

    The power supply sends its details that way, in "pwsResponse". The network
    name is in there, and nothing says what the other values are.
    """
    result = dict(value)

    if DYNAMIC_TYPE in result and isinstance(result.get(DYNAMIC_CONTENT), list):
        result[DYNAMIC_CONTENT] = REDACTED

    messages = result.get(DATA_SECTION_DYNAMIC)
    if isinstance(messages, Mapping):
        result[DATA_SECTION_DYNAMIC] = {
            message_type: REDACTED if isinstance(content, list) else content
            for message_type, content in messages.items()
        }

    return result
