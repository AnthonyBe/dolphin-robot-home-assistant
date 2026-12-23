"""Global test configuration for MyDolphin Plus integration tests."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import re
import sys
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator

# Home Assistant's test tools were renamed. The minimum version needs the old
# package and current releases need the new one, so let the tests import either
# by the old name. Both load themselves as a pytest plugin.
OLD_TOOLS = "pytest_homeassistant_custom_component"
NEW_TOOLS = "pytest_homeassistant"

if importlib.util.find_spec(OLD_TOOLS) is None:
    for submodule in ("", ".common"):
        sys.modules[OLD_TOOLS + submodule] = importlib.import_module(
            NEW_TOOLS + submodule
        )

# How Home Assistant's logs blame an integration for deprecated or blocking use
HA_REPORT = re.compile(r"(Detected |The deprecated ).*mydolphin_plus", re.DOTALL)


@pytest.fixture(autouse=True)
def fail_on_ha_report(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail a test when Home Assistant reports a problem with the integration."""
    yield
    reports = [
        record.getMessage()
        for phase in ("setup", "call", "teardown")
        for record in caplog.get_records(phase)
        if record.levelno >= logging.WARNING and HA_REPORT.search(record.getMessage())
    ]
    assert reports == []
