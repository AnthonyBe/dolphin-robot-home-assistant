"""Hide what identifies the user or their robot in text for the log."""

import re
from collections.abc import Iterable
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data

from .consts import TO_REDACT


def redact(value: Any, identifiers: Iterable[str | None]) -> str:
    """
    Return a value as text that is safe to log.

    Users attach logs to public issues. Topic names and messages can contain an
    identifier, so hide those wherever they are, not only under known keys.
    """
    text = str(async_redact_data(value, TO_REDACT))

    # The longest first, in case one identifier starts with another
    known = sorted((str(item) for item in identifiers if item), key=len, reverse=True)
    if not known:
        return text

    pattern = "|".join(re.escape(item) for item in known)
    return re.sub(pattern, REDACTED, text, flags=re.IGNORECASE)
