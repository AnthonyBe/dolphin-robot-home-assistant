"""Tests for how soon the robot's reports reach the entities."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.mydolphin_plus.common.consts import DOMAIN

from .cloud import CLEANING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .cloud import Cloud

DOCKED = {"systemState": {"pwsState": "holdWeekly", "robotState": "notConnected"}}


async def _wait(hass: HomeAssistant, cloud: Cloud, seconds: int) -> None:
    """Let time pass a second at a time, well short of the 30 second poll."""
    for _ in range(seconds):
        cloud.freezer.tick(timedelta(seconds=1.1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def test_report_after_a_command_shows_soon(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The refresh a command makes doesn't hold back the robot's answer to it."""
    await cloud.set_up()

    for service, report, expected in (
        ("start", CLEANING, "cleaning"),
        ("pause", DOCKED, "docked"),
    ):
        # Longer than any cooldown, so only the command's own refresh counts
        await cloud.settle()
        await _wait(hass, cloud, 12)

        await hass.services.async_call(
            "vacuum", service, {ATTR_ENTITY_ID: "vacuum.willy"}, blocking=True
        )
        await _wait(hass, cloud, 1)
        cloud.shadow.update(report)
        cloud.robot.report(report)
        await _wait(hass, cloud, 2)

        assert hass.states.get("vacuum.willy").state == expected


async def test_a_burst_of_reports_refreshes_once(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The robot can send many reports at once, which share one refresh."""
    await cloud.set_up()
    await _wait(hass, cloud, 12)
    coordinator = cloud.entry.runtime_data

    # Recent, so the first report doesn't refresh at once
    coordinator._last_mqtt_refresh = time.time()

    with patch.object(
        coordinator,
        "_set_system_status_details",
        wraps=coordinator._set_system_status_details,
    ) as refresh:
        for signal in range(30):
            cloud.robot.report({"debug": {"WIFI_RSSI": -40 - signal}})
        await _wait(hass, cloud, 3)

    assert refresh.call_count == 1
    # New installs get different entity IDs on different Home Assistant versions
    signal_sensor = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, "sensor_serial1_willy_rssi"
    )
    assert hass.states.get(signal_sensor).state == "-69"
