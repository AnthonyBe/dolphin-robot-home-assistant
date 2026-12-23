"""Tests for setting up, unloading and removing the integration."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_START, STATE_UNAVAILABLE
from homeassistant.core import CoreState
from homeassistant.helpers import issue_registry as ir

from custom_components.mydolphin_plus.common.consts import CONFIGURATION_FILE
from custom_components.mydolphin_plus.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .cloud import MOTOR, SERIAL

if TYPE_CHECKING:
    from typing import Any

    from homeassistant.core import HomeAssistant

    from .cloud import Cloud


async def test_unload_and_reload(hass: HomeAssistant, cloud: Cloud) -> None:
    """Unloading disconnects, and loading again brings the robot back."""
    await cloud.set_up()
    first = cloud.robot

    assert await hass.config_entries.async_unload(cloud.entry.entry_id)
    await hass.async_block_till_done()

    assert cloud.entry.state is ConfigEntryState.NOT_LOADED
    assert first.disconnected
    assert hass.states.get("vacuum.willy").state == STATE_UNAVAILABLE

    await cloud.set_up()

    assert cloud.robot is not first
    assert hass.states.get("vacuum.willy").state == "docked"


async def test_waits_for_home_assistant_to_start(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The robot connects once Home Assistant has started, not during startup."""
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(cloud.entry.entry_id)
    await hass.async_block_till_done()
    assert not cloud.connections

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    await cloud.settle()

    assert hass.states.get("vacuum.willy").state == "docked"


async def test_unload_before_start(hass: HomeAssistant, cloud: Cloud) -> None:
    """An entry removed during startup never connects."""
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(cloud.entry.entry_id)
    await hass.async_block_till_done()

    await hass.config_entries.async_remove(cloud.entry.entry_id)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    await cloud.settle()

    assert not cloud.connections


async def test_remove_forgets_the_login(
    hass: HomeAssistant, cloud: Cloud, hass_storage: dict[str, Any]
) -> None:
    """Removing the integration removes its stored tokens."""
    await cloud.set_up()

    await hass.config_entries.async_remove(cloud.entry.entry_id)
    await hass.async_block_till_done()

    assert cloud.entry.entry_id not in hass_storage[CONFIGURATION_FILE]["data"]


async def test_diagnostics(hass: HomeAssistant, cloud: Cloud) -> None:
    """Diagnostics cover both devices and hide what identifies the robot."""
    await cloud.set_up()

    data = await async_get_config_entry_diagnostics(hass, cloud.entry)

    assert len(data["device"]["home_assistant"]["entities"]) == 15
    assert len(data["power_supply_device"]["home_assistant"]["entities"]) == 6
    assert SERIAL not in str(data)
    assert MOTOR not in str(data)
    assert "me@example.com" not in str(data)


async def test_offline_for_a_day_raises_a_repair(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The repair works through a real setup, and survives a reload."""
    await cloud.set_up()
    await cloud.report(isConnected={"connected": False})
    cloud.freezer.tick(timedelta(hours=12))
    assert await hass.config_entries.async_reload(cloud.entry.entry_id)
    await cloud.settle()

    issue_id = f"robot_offline_{cloud.entry.entry_id}"
    issues = ir.async_get(hass)
    assert issues.async_get_issue("mydolphin_plus", issue_id) is None

    cloud.freezer.tick(timedelta(hours=12))
    await cloud.settle()
    assert issues.async_get_issue("mydolphin_plus", issue_id) is not None

    await cloud.report(isConnected={"connected": True})
    assert issues.async_get_issue("mydolphin_plus", issue_id) is None
