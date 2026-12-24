"""Tests for every entity, from the robot's reports to the commands it is sent."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.mydolphin_plus.common.consts import DOMAIN

from .cloud import CLEANING, DOCKED, SERIAL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .cloud import Cloud

# By unique ID, because Home Assistant has changed the entity IDs it suggests for
# new installs. A changed unique ID loses the entity's history and settings
DOCKED_STATES = {
    "binary_sensor_serial1_willy_aws_broker": "on",
    "binary_sensor_serial1_willy_power_supply_connection": "on",
    "button_serial1_willy_reset_filter_indicator": "unknown",
    "light_serial1_willy_led": "on",
    "number_serial1_willy_cycle_time": "120",
    "number_serial1_willy_led_intensity": "80",
    "remote_serial1_willy": "off",
    "select_serial1_willy_led_mode": "1",
    "sensor_serial1_willy_clean_mode": "ultra",
    "sensor_serial1_willy_cycle_count": "43",
    "sensor_serial1_willy_cycle_time_left": "0.0",
    "sensor_serial1_willy_filter_status": "empty",
    "sensor_serial1_willy_network_name": "Pool",
    "sensor_serial1_willy_power_supply_error": "0",
    "sensor_serial1_willy_power_supply_status": "holdweekly",
    "sensor_serial1_willy_robot_error": "0",
    "sensor_serial1_willy_robot_status": "notconnected",
    "sensor_serial1_willy_robot_type": "Q7",
    "sensor_serial1_willy_rssi": "-42",
    "sensor_serial1_willy_status": "holdweekly",
    "vacuum_serial1_willy": "docked",
}
STAY_AVAILABLE = {
    "binary_sensor_serial1_willy_aws_broker",
    "binary_sensor_serial1_willy_power_supply_connection",
}


def _states(hass: HomeAssistant, cloud: Cloud) -> dict[str, str]:
    """Return every entity's state by its unique ID."""
    entries = er.async_entries_for_config_entry(
        er.async_get(hass), cloud.entry.entry_id
    )
    return {
        entry.unique_id: hass.states.get(entry.entity_id).state for entry in entries
    }


def _remote(hass: HomeAssistant) -> str:
    """Return the remote's entity ID, which new installs take from its name."""
    return er.async_get(hass).async_get_entity_id(
        "remote", DOMAIN, "remote_serial1_willy"
    )


async def _call(hass: HomeAssistant, action: str, entity_id: str, **data: Any) -> None:
    domain, service = action.split(".")
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


async def test_docked_robot(hass: HomeAssistant, cloud: Cloud) -> None:
    """Setting up creates every entity, with its unique ID and the robot's state."""
    await cloud.set_up()

    assert _states(hass, cloud) == DOCKED_STATES


async def test_robot_links_to_its_power_supply(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """Both devices exist after setup, with their own details."""
    await cloud.set_up()

    devices = {
        next(iter(device.identifiers))[1]: device
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), cloud.entry.entry_id
        )
    }
    robot = devices[SERIAL]
    power_supply = devices[f"{SERIAL}_power_supply"]

    assert robot.via_device_id == power_supply.id
    assert robot.model == "DOLPHIN AQUAWIZE AW6"
    assert robot.sw_version == "6.05"
    assert power_supply.sw_version == "10.2011"


async def test_cleaning_robot(hass: HomeAssistant, cloud: Cloud) -> None:
    """A clean in progress shows in the vacuum, status and time left."""
    await cloud.set_up()

    started = int(time.time()) - 1800
    await cloud.report(
        **CLEANING,
        cycleInfo={
            "cleaningMode": {"mode": "all", "cycleTime": 120},
            "cycleStartTimeUTC": started,
        },
    )

    vacuum = hass.states.get("vacuum.willy")
    assert vacuum.state == "cleaning"
    assert vacuum.attributes["fan_speed"] == "all"
    assert vacuum.attributes["fan_speed_list"] == [
        "all",
        "floor",
        "short",
        "ultra",
        "water",
        "pickup",
    ]
    assert hass.states.get("sensor.willy_status").state == "cleaning"
    assert hass.states.get("sensor.willy_robot_status").state == "scanning"
    left = float(hass.states.get("sensor.willy_cycle_time_left").state)
    assert left == pytest.approx(1.5, abs=0.02)


@pytest.mark.parametrize(
    ("system_state", "mode", "expected"),
    [
        ({"pwsState": "on", "robotState": "scanning"}, "pickup", "returning"),
        ({"pwsState": "on", "robotState": "fault"}, "all", "error"),
        ({"pwsState": "error", "robotState": "notConnected"}, "all", "error"),
        ({"pwsState": "off", "robotState": "finished"}, "all", "docked"),
    ],
)
async def test_vacuum_activity(
    hass: HomeAssistant, cloud: Cloud, system_state: dict, mode: str, expected: str
) -> None:
    """The vacuum's activity comes from the robot, power supply and mode."""
    await cloud.set_up()
    await cloud.report(
        systemState=system_state,
        cycleInfo={"cleaningMode": {"mode": mode, "cycleTime": 5}},
    )

    assert hass.states.get("vacuum.willy").state == expected


async def test_offline_robot(hass: HomeAssistant, cloud: Cloud) -> None:
    """Only the two connection sensors mean anything while it is offline."""
    await cloud.set_up()
    await cloud.report(isConnected={"connected": False})

    unavailable = {
        unique_id
        for unique_id, state in _states(hass, cloud).items()
        if state == STATE_UNAVAILABLE
    }
    assert unavailable == set(DOCKED_STATES) - STAY_AVAILABLE
    connection = hass.states.get("binary_sensor.willy_power_supply_connection")
    assert connection.state == "off"

    entity = hass.data["entity_components"]["vacuum"].get_entity("vacuum.willy")
    with pytest.raises(HomeAssistantError) as error:
        await entity.async_start()
    assert error.value.translation_key == "robot_offline"
    assert cloud.robot.commands == []

    await cloud.report(isConnected={"connected": True})
    assert hass.states.get("vacuum.willy").state == "docked"


@pytest.mark.parametrize(
    ("action", "entity_id", "data", "command"),
    [
        ("vacuum.start", "vacuum.willy", {}, {"cleaningMode": {"mode": "ultra"}}),
        (
            "vacuum.return_to_base",
            "vacuum.willy",
            {},
            {"cleaningMode": {"mode": "pickup"}},
        ),
        (
            "vacuum.set_fan_speed",
            "vacuum.willy",
            {"fan_speed": "floor"},
            {"cleaningMode": {"mode": "floor"}},
        ),
        (
            "light.turn_off",
            "light.willy_led",
            {},
            {"led": {"ledEnable": False, "ledIntensity": 80, "ledMode": 1}},
        ),
        (
            "light.turn_on",
            "light.willy_led",
            {},
            {"led": {"ledEnable": True, "ledIntensity": 80, "ledMode": 1}},
        ),
        (
            "number.set_value",
            "number.willy_led_intensity",
            {"value": 40},
            {"led": {"ledEnable": True, "ledIntensity": 40, "ledMode": 1}},
        ),
        (
            "select.select_option",
            "select.willy_led_mode",
            {"option": "3"},
            {"led": {"ledEnable": True, "ledIntensity": 80, "ledMode": 3}},
        ),
        (
            "button.press",
            "button.willy_reset_filter_indicator",
            {},
            {"filterBagIndication": {"resetFbi": True}},
        ),
    ],
)
async def test_commands(  # noqa: PLR0913
    hass: HomeAssistant,
    cloud: Cloud,
    action: str,
    entity_id: str,
    data: dict,
    command: dict,
) -> None:
    """Each action sends the robot exactly one command."""
    await cloud.set_up()

    await _call(hass, action, entity_id, **data)

    assert cloud.robot.commands == [command]


async def test_unchanged_fan_speed_sends_nothing(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """Choosing the current mode would start a clean for no reason."""
    await cloud.set_up()

    await _call(hass, "vacuum.set_fan_speed", "vacuum.willy", fan_speed="ultra")

    assert cloud.robot.commands == []


@pytest.mark.parametrize("action", ["vacuum.pause", "vacuum.stop"])
async def test_pause_and_stop(hass: HomeAssistant, cloud: Cloud, action: str) -> None:
    """Both turn a cleaning robot off, and leave a docked one alone."""
    await cloud.set_up()

    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands == []

    await cloud.report(**CLEANING)
    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands == [{"systemState": {"pwsState": "off"}}]


@pytest.mark.parametrize("action", ["vacuum.pause", "vacuum.stop"])
async def test_stopping_a_robot_that_shows_docked(
    hass: HomeAssistant, cloud: Cloud, action: str
) -> None:
    """It can be programming, or just started and yet to report it."""
    off = {"systemState": {"pwsState": "off"}}
    await cloud.set_up()

    await _call(hass, "vacuum.start", "vacuum.willy")
    assert hass.states.get("vacuum.willy").state == "docked"
    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands == [{"cleaningMode": {"mode": "ultra"}}, off]

    # The stop could be lost, so a second press sends it again
    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands[2:] == [off]

    # The start is over, so a late report of it sends no cycle time
    cloud.robot.report({"systemState": {"pwsState": "on", "robotState": "init"}})
    assert cloud.robot.commands[3:] == []

    # The report has arrived, but the vacuum hasn't refreshed yet
    await cloud.wait(61)
    cloud.robot.report(DOCKED)
    await cloud.wait(3)
    cloud.robot.commands.clear()
    cloud.robot.report({"systemState": {"pwsState": "on", "robotState": "init"}})
    assert hass.states.get("vacuum.willy").state == "docked"
    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands == [off]

    cloud.robot.commands.clear()
    await cloud.report(systemState={"pwsState": "programming"})
    assert hass.states.get("vacuum.willy").state == "docked"
    await _call(hass, action, "vacuum.willy")
    assert cloud.robot.commands == [off]


async def test_a_start_the_robot_ignored_expires(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """Stopping a robot that never started sends nothing after a minute."""
    await cloud.set_up()
    await _call(hass, "vacuum.start", "vacuum.willy")
    await cloud.wait(61)
    cloud.robot.commands.clear()

    await _call(hass, "vacuum.stop", "vacuum.willy")

    assert cloud.robot.commands == []


async def test_cycle_time(hass: HomeAssistant, cloud: Cloud) -> None:
    """The cycle time can only change during a clean."""
    await cloud.set_up()

    with pytest.raises(ServiceValidationError) as error:
        await _call(hass, "number.set_value", "number.willy_cycle_time", value=90)
    assert error.value.translation_key == "cycle_time_needs_cleaning"
    assert cloud.robot.commands == []

    await cloud.report(**CLEANING)
    await _call(hass, "number.set_value", "number.willy_cycle_time", value=90)
    assert cloud.robot.commands == [{"cycleInfo": {"cycleTime": 90}}]


async def test_remote_drives_a_cleaning_robot(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """Each direction goes to the robot, and the remote follows manual mode."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    remote = _remote(hass)
    assert hass.states.get(remote).state == "off"

    await _call(hass, "remote.turn_on", remote)
    await cloud.wait(3)
    assert hass.states.get(remote).state == "on"
    assert hass.states.get(remote).attributes["current_activity"] == "stop"

    await _call(hass, "remote.send_command", remote, command=["left", "stop"])
    await _call(hass, "remote.turn_on", remote, activity="forward")
    await cloud.wait(3)
    state = hass.states.get(remote)
    assert state.state == "on"
    assert state.attributes["current_activity"] == "forward"
    assert state.attributes["activity"] == "forward"

    await _call(hass, "remote.turn_off", remote)
    await cloud.wait(3)
    assert hass.states.get(remote).state == "off"
    assert hass.states.get(remote).attributes["current_activity"] is None

    assert [command["content"] for command in cloud.robot.commands] == [
        {"speed": 0, "direction": "stop"},
        {"speed": 100, "direction": "left"},
        {"speed": 0, "direction": "stop"},
        {"speed": 100, "direction": "forward"},
        {"rcMode": "exit"},
    ]
    assert all(
        (command["type"], command["description"]) == ("pwsRequest", "joystick")
        for command in cloud.robot.commands
    )


async def test_remote_turns_off_at_once(
    hass: HomeAssistant, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turning off right after turning on works before anything comes back."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    monkeypatch.setattr(cloud.robot, "report_dynamic", lambda _message: None)

    await _call(hass, "remote.turn_on", _remote(hass), activity="forward")
    await _call(hass, "remote.turn_off", _remote(hass))

    assert [command["content"] for command in cloud.robot.commands] == [
        {"speed": 100, "direction": "forward"},
        {"rcMode": "exit"},
    ]


@pytest.mark.parametrize("power_supply", ["on", "programming"])
async def test_remote_leaves_manual_mode_after_a_reload(
    hass: HomeAssistant, cloud: Cloud, power_supply: str
) -> None:
    """Manual mode isn't in the shadow, so a reload forgets it; off still works."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    await _call(hass, "remote.turn_on", _remote(hass), activity="forward")

    await cloud.report(systemState={"pwsState": power_supply})

    assert await hass.config_entries.async_reload(cloud.entry.entry_id)
    await cloud.settle()
    assert hass.states.get(_remote(hass)).state == "off"

    await _call(hass, "remote.turn_off", _remote(hass))
    assert [command["content"] for command in cloud.robot.commands] == [
        {"rcMode": "exit"}
    ]


async def test_remote_reads_either_message_shape(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """A direction can also arrive outside the content, or with no content."""
    await cloud.set_up()
    await cloud.report(**CLEANING)

    cloud.robot.report_dynamic({"type": "pwsRequest", "direction": "left"})
    await cloud.wait(3)
    assert hass.states.get(_remote(hass)).state == "on"

    cloud.robot.report_dynamic({"type": "pwsRequest", "rcMode": "exit"})
    await cloud.wait(3)
    assert hass.states.get(_remote(hass)).state == "off"


async def test_stopping_the_robot_ends_manual_mode(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """Manual mode doesn't outlast the clean, or come back with the next one."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    remote = _remote(hass)
    await _call(hass, "remote.turn_on", remote, activity="forward")

    # Reports while it runs leave it alone
    for report in (
        {"debug": {"WIFI_RSSI": -50}},
        {"systemState": {"pwsState": "programming"}},
    ):
        cloud.robot.report(report)
        await cloud.wait(2)
        assert hass.states.get(remote).state == "on"

    cloud.robot.report(
        {"systemState": {"pwsState": "holdWeekly", "robotState": "notConnected"}}
    )
    await cloud.wait(3)
    assert hass.states.get(remote).state == "off"

    cloud.robot.report(CLEANING)
    await cloud.wait(3)
    assert hass.states.get(remote).state == "off"


@pytest.mark.parametrize("activity", ["stop", "left"])
async def test_manual_mode_times_out_with_the_robot(
    hass: HomeAssistant, cloud: Cloud, activity: str
) -> None:
    """The robot leaves manual mode 10 seconds after the last command."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    remote = _remote(hass)

    await _call(hass, "remote.turn_on", remote, activity="forward")
    await cloud.wait(8)

    # A new command starts the 10 seconds again
    await _call(hass, "remote.turn_on", remote, activity=activity)
    await cloud.wait(9)
    assert hass.states.get(remote).state == "on"

    await cloud.wait(4)
    assert hass.states.get(remote).state == "off"
    assert hass.states.get(remote).attributes["current_activity"] is None

    # Nothing is sent, as the robot has already left it
    assert len(cloud.robot.commands) == 2


async def test_remote_drives_while_programming(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The vacuum shows docked while programming, but the robot still runs."""
    await cloud.set_up()
    await cloud.report(systemState={"pwsState": "programming"})

    await _call(hass, "remote.turn_on", _remote(hass), activity="left")

    assert cloud.robot.commands[-1]["content"]["direction"] == "left"


async def test_a_command_during_unloading_starts_no_timer(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """A message can still arrive while the connection closes."""
    await cloud.set_up()
    client = cloud.robot.client

    cloud.robot.report_dynamic({"type": "pwsRequest", "direction": "left"})
    client._is_closed = True
    await hass.async_block_till_done()

    assert client._cancel_manual_mode_timer is None


async def test_unloading_stops_the_manual_mode_timer(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """No timer is left behind, which Home Assistant's test tools check for."""
    await cloud.set_up()
    await cloud.report(**CLEANING)
    await _call(hass, "remote.turn_on", _remote(hass), activity="forward")
    await hass.async_block_till_done()
    client = cloud.robot.client
    assert client._cancel_manual_mode_timer is not None

    assert await hass.config_entries.async_unload(cloud.entry.entry_id)

    assert client._cancel_manual_mode_timer is None


async def test_remote_refuses_a_docked_robot(hass: HomeAssistant, cloud: Cloud) -> None:
    """Driving a robot that isn't running says why it can't."""
    await cloud.set_up()
    remote = _remote(hass)

    for action, data in (
        ("remote.turn_on", {}),
        ("remote.toggle", {}),
        ("remote.send_command", {"command": "forward"}),
    ):
        with pytest.raises(ServiceValidationError) as error:
            await _call(hass, action, remote, **data)
        assert error.value.translation_key == "manual_control_needs_running"

    # It is already off, so there is nothing to refuse
    await _call(hass, "remote.turn_off", remote)

    assert cloud.robot.commands == []


async def test_remote_keeps_its_entity_id(hass: HomeAssistant, cloud: Cloud) -> None:
    """The name tells it from the vacuum, without moving an existing entity."""
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "remote",
        DOMAIN,
        "remote_serial1_willy",
        suggested_object_id="poolbot",
        config_entry=cloud.entry,
    )

    await cloud.set_up()

    state = hass.states.get("remote.poolbot")
    assert state.state == "off"
    assert state.attributes["friendly_name"] == "Willy Manual Control"
    assert hass.states.get("vacuum.willy").attributes["friendly_name"] == "Willy"


async def test_error_fires_an_event(hass: HomeAssistant, cloud: Cloud) -> None:
    """An error from this clean shows its code and fires an event."""
    await cloud.set_up()
    events = async_capture_events(hass, "mydolphin_plus_error")

    # The docked robot's stored error is from an earlier clean
    assert hass.states.get("sensor.willy_robot_error").state == "0"
    assert events == []

    await cloud.report(robotError={"errorCode": 7, "turnOnCount": 43})

    state = hass.states.get("sensor.willy_robot_error")
    assert state.state == "7"
    assert state.attributes["icon"] == "mdi:robot-vacuum-variant-alert"
    assert len(events) == 1
    assert events[0].data["state"] == 7
    assert events[0].data["Robot Name"] == "Willy"
    assert events[0].data["instructions"]


@pytest.mark.parametrize(
    ("level", "expected", "icon"),
    [
        (25, "partially_full", "mdi:gauge-low"),
        (74, "getting_full", "mdi:gauge"),
        (100, "full", "mdi:gauge-full"),
        (102, "not_available", "mdi:robot-confused-outline"),
    ],
)
async def test_filter_status(
    hass: HomeAssistant, cloud: Cloud, level: int, expected: str, icon: str
) -> None:
    """The filter's level shows as a name and an icon."""
    await cloud.set_up()
    await cloud.report(filterBagIndication={"state": level})

    state = hass.states.get("sensor.willy_filter_status")
    assert (state.state, state.attributes["icon"]) == (expected, icon)


async def test_m700_has_a_temperature(hass: HomeAssistant, cloud: Cloud) -> None:
    """Only M700 robots measure the water, and are asked for it."""
    cloud.answer(family="M700")
    await cloud.set_up()

    assert cloud.robot.commands[0]["description"] == "temperature"

    cloud.robot.report_dynamic(
        {"type": "iotResponse", "content": {"temperature": 2650}}
    )
    await cloud.settle()

    assert float(hass.states.get("sensor.willy_temperature").state) == 26.5
