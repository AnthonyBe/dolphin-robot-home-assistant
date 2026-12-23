"""Global test configuration for MyDolphin Plus integration tests."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import re
import sys
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

# Home Assistant's test tools were renamed. The minimum version needs the old
# package and current releases need the new one, so let the tests import either
# by the old name. Both load themselves as a pytest plugin.
OLD_TOOLS = "pytest_homeassistant_custom_component"
NEW_TOOLS = "pytest_homeassistant"

if importlib.util.find_spec(OLD_TOOLS) is None:
    for submodule in ("", ".common", ".test_util", ".test_util.aiohttp"):
        sys.modules[OLD_TOOLS + submodule] = importlib.import_module(
            NEW_TOOLS + submodule
        )

# These import the test tools, so they have to follow the aliases above
from custom_components.mydolphin_plus.managers.aws_client import AWSClient  # noqa: E402

from .cloud import Cloud  # noqa: E402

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


@pytest.fixture
async def cloud(
    hass: HomeAssistant,
    enable_custom_integrations: None,  # noqa: ARG001
    freezer: FrozenDateTimeFactory,
    aioclient_mock: Any,
    hass_storage: dict[str, Any],
) -> AsyncGenerator[Cloud]:
    """Return a robot's cloud account, not yet set up in Home Assistant."""
    fake = Cloud(hass, freezer, aioclient_mock, hass_storage)

    with patch.object(
        AWSClient, "_get_client", autospec=True, side_effect=fake.connect
    ):
        yield fake

        # Stops its timers, which current test tools check for
        if fake.entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(fake.entry.entry_id)
