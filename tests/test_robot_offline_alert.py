"""Tests for the repair raised when the robot stays offline."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import (
    DOMAIN,
    ROBOT_OFFLINE_ALERT_AFTER,
)
from custom_components.mydolphin_plus.managers.config_manager import ConfigManager
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

ONLINE = {"isConnected": {"connected": True}}
OFFLINE = {"isConnected": {"connected": False}}
JUST_UNDER = ROBOT_OFFLINE_ALERT_AFTER - timedelta(minutes=1)


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return the robot's config entry."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    return entry


async def _start(
    hass: HomeAssistant, entry: MockConfigEntry
) -> MyDolphinPlusCoordinator:
    """Return a connected coordinator with its settings loaded from storage."""
    config_manager = ConfigManager(hass, entry)
    await config_manager.initialize({})

    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = hass
    coordinator._config_manager = config_manager
    coordinator._api = SimpleNamespace(
        data={"Robot Name": "Willy"}, status=ConnectivityStatus.CONNECTED
    )
    coordinator._aws_client = SimpleNamespace(
        data={}, status=ConnectivityStatus.CONNECTED
    )
    coordinator._aws_down_since = None
    coordinator._reconnect_pending = False
    coordinator._reauth_in_progress = False
    # Far enough ahead that a refresh never calls the API or AWS
    coordinator._last_update_api = dt_util.utcnow().timestamp() + 10**9
    coordinator._last_update_ws = coordinator._last_update_api
    coordinator._set_system_status_details = lambda: None

    return coordinator


async def _refresh(coordinator: MyDolphinPlusCoordinator, shadow: dict) -> None:
    coordinator._aws_client.data = shadow
    await coordinator._async_update_data()


def _issue(hass: HomeAssistant, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, f"robot_offline_{entry.entry_id}")


async def test_repair_after_a_day_offline(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """The repair appears after a day, not before, and names the robot."""
    await hass.config.async_set_time_zone("Australia/Sydney")
    freezer.move_to("2026-12-18 22:45:00+00:00")
    coordinator = await _start(hass, entry)

    await _refresh(coordinator, OFFLINE)
    freezer.tick(JUST_UNDER)
    await _refresh(coordinator, OFFLINE)
    assert _issue(hass, entry) is None

    freezer.tick(timedelta(minutes=1))
    await _refresh(coordinator, OFFLINE)

    issue = _issue(hass, entry)
    assert issue.translation_key == "robot_offline"
    assert issue.translation_placeholders == {
        "name": "Willy",
        "since": "2026-12-19 09:45",
    }


async def test_restart_does_not_reset_the_day(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Restarting Home Assistant keeps counting from when the robot dropped off."""
    await _refresh(await _start(hass, entry), OFFLINE)
    freezer.tick(JUST_UNDER)

    restarted = await _start(hass, entry)
    await _refresh(restarted, {})
    await _refresh(restarted, OFFLINE)
    assert _issue(hass, entry) is None

    freezer.tick(timedelta(minutes=1))
    await _refresh(restarted, OFFLINE)
    assert _issue(hass, entry) is not None


async def test_back_online_clears_the_repair(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Coming back clears the repair, and the next drop starts a new day."""
    coordinator = await _start(hass, entry)
    await _refresh(coordinator, OFFLINE)
    freezer.tick(ROBOT_OFFLINE_ALERT_AFTER)
    await _refresh(coordinator, OFFLINE)
    assert _issue(hass, entry) is not None

    await _refresh(coordinator, ONLINE)
    assert _issue(hass, entry) is None

    await _refresh(coordinator, OFFLINE)
    freezer.tick(JUST_UNDER)
    await _refresh(coordinator, OFFLINE)
    assert _issue(hass, entry) is None


async def test_brief_drops_never_raise_it(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """A robot that keeps reconnecting is not offline for a day."""
    coordinator = await _start(hass, entry)

    for _ in range(4):
        await _refresh(coordinator, OFFLINE)
        freezer.tick(timedelta(hours=12))
        await _refresh(coordinator, ONLINE)

    assert _issue(hass, entry) is None


async def test_reloading_keeps_it_ignored(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Someone who has put the robot away only has to ignore the repair once."""
    coordinator = await _start(hass, entry)
    await _refresh(coordinator, OFFLINE)
    freezer.tick(ROBOT_OFFLINE_ALERT_AFTER)
    await _refresh(coordinator, OFFLINE)
    issue_id = f"robot_offline_{entry.entry_id}"
    ir.async_ignore_issue(hass, DOMAIN, issue_id, ignore=True)

    async def close() -> None:
        return None

    coordinator._aws_client.close = close
    coordinator._api.terminate = close
    coordinator._mqtt_debouncer = Mock()
    await coordinator.terminate()
    await _refresh(await _start(hass, entry), OFFLINE)

    assert _issue(hass, entry).dismissed_version is not None
