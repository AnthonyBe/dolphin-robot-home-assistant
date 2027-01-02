"""Tests for what the diagnostics download shows and hides."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import DEFAULT_NAME, DOMAIN
from custom_components.mydolphin_plus.diagnostics import (
    _async_device_as_dict,
    async_get_config_entry_diagnostics,
)
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)

from .cloud import DYNAMIC_TOPIC, PWS_RESPONSE

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .cloud import Cloud

NETWORK_NAME = "sensor.willy_power_supply_willy_network_name"


def _make_coordinator() -> MyDolphinPlusCoordinator:
    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator._config_manager = SimpleNamespace(
        get_debug_data=lambda: {
            "username": "someone@example.com",
            "api-token": "old-token",
            "id-token": "id-token",
            "refresh-token": "refresh-token",
            "serial-number": "S1234",
            "motor-unit-serial": "G1234",
            "last-token-fetch": 1795500000.0,
            "id-token-expires-at": 1795503600,
            "last-aws-credentials-fetch": 1795500000.0,
            "aws_credentials_expiry": 1795506600,
        },
        motor_unit_serial="G1234",
        serial_number="S1234",
        config_data=SimpleNamespace(username="someone@example.com"),
    )
    coordinator._api = SimpleNamespace(
        status=ConnectivityStatus.CONNECTED,
        data={
            "Robot Name": "Poolbot",
            "Motor Unit Serial": "G1234",
            "Token": "token",
            "AccessKeyId": "key-id",
            "SecretAccessKey": "secret",
        },
    )
    coordinator._aws_client = SimpleNamespace(
        status=ConnectivityStatus.DISCONNECTED,
        data={
            "robotSerial": "M1234",
            "dynamicTopics": ["Maytronics/M1234/main"],
            "wifi": {"netName": "HomeNetwork"},
            "systemState": {"robotType": "Q7"},
        },
        network_name="HomeNetwork",
    )
    coordinator._aws_down_since = time.monotonic() - 90
    coordinator._reconnect_pending = True
    coordinator._reconnection_attempts = 2
    coordinator._reauth_in_progress = False

    return coordinator


def _diagnostics() -> dict:
    return _make_coordinator().get_shareable_debug_data()


def test_diagnostics_hide_secrets_and_identifiers() -> None:
    """Tokens, keys, the username, serial numbers and the Wi-Fi name are hidden."""
    data = _diagnostics()

    for key in (
        "username",
        "api-token",
        "id-token",
        "refresh-token",
        "serial-number",
        "motor-unit-serial",
    ):
        assert data["config"][key] == REDACTED

    for key in ("Motor Unit Serial", "Token", "AccessKeyId", "SecretAccessKey"):
        assert data["api"][key] == REDACTED

    assert data["aws_client"]["robotSerial"] == REDACTED
    assert data["aws_client"]["dynamicTopics"] == REDACTED
    assert data["aws_client"]["wifi"]["netName"] == REDACTED

    for value in ("G1234", "M1234", "S1234", "HomeNetwork", "someone@example.com"):
        assert value not in str(data)


def test_diagnostics_show_token_times() -> None:
    """The times tokens were fetched and expire stay visible."""
    config = _diagnostics()["config"]

    assert config["last-token-fetch"] == 1795500000.0
    assert config["id-token-expires-at"] == 1795503600
    assert config["last-aws-credentials-fetch"] == 1795500000.0
    assert config["aws_credentials_expiry"] == 1795506600


def test_diagnostics_show_connection_state() -> None:
    """Both connections' status and the AWS retry state are shown."""
    connection = _diagnostics()["connection"]

    assert connection["api_status"] == ConnectivityStatus.CONNECTED
    assert connection["aws_status"] == ConnectivityStatus.DISCONNECTED
    assert 90 <= connection["aws_down_seconds_since_drop_or_retry"] < 100
    assert connection["reconnect_running"] is True
    assert connection["reconnect_attempts"] == 2
    assert connection["reauth_in_progress"] is False


def test_diagnostics_show_no_down_time_while_connected() -> None:
    """With the AWS connection up, the down time is empty."""
    coordinator = _make_coordinator()
    coordinator._aws_down_since = None

    connection = coordinator.get_device_debug_data()["connection"]

    assert connection["aws_down_seconds_since_drop_or_retry"] is None


async def test_diagnostics_list_the_entrys_entities(hass: HomeAssistant) -> None:
    """The robot's entities are listed from the device this entry owns."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    robot_ids = {(DEFAULT_NAME, "S1")}

    robot = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=robot_ids, name="Poolbot"
    )
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "status", config_entry=entry, device_id=robot.id
    )

    coordinator = _make_coordinator()
    coordinator.hass = hass
    coordinator._config_manager.entry = entry

    data = _async_device_as_dict(hass, coordinator.find_device(robot_ids))

    assert data["home_assistant"]["name"] == "Poolbot"
    assert len(data["home_assistant"]["entities"]) == 1


async def test_diagnostics_hide_the_network_name_sensor(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """The Wi-Fi name is hidden as a sensor's state too, but not that it's missing."""
    cloud.shadow["wifi"] = {"netName": "HomeNetwork"}
    await cloud.set_up()
    assert hass.states.get(NETWORK_NAME).state == "HomeNetwork"

    data = await async_get_config_entry_diagnostics(hass, cloud.entry)

    assert "HomeNetwork" not in str(data)
    assert _state(data, NETWORK_NAME) == REDACTED

    hass.states.async_set(NETWORK_NAME, STATE_UNAVAILABLE)
    data = await async_get_config_entry_diagnostics(hass, cloud.entry)

    assert _state(data, NETWORK_NAME) == STATE_UNAVAILABLE


async def test_diagnostics_hide_the_power_supplys_details(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """
    The power supply's list of details is hidden, as nothing says what's in it.

    It has the Wi-Fi name and a hardware code. The rest of what it sends is shown.
    """
    await cloud.set_up()
    cloud.robot._send(DYNAMIC_TOPIC, PWS_RESPONSE)
    cloud.robot._send(
        DYNAMIC_TOPIC, {"type": "pwsRequest", "content": {"rcMode": "exit"}}
    )
    await hass.async_block_till_done()
    stored = cloud.entry.runtime_data.aws_data["dynamic"]
    assert stored["pwsResponse"] == PWS_RESPONSE["content"]

    data = await async_get_config_entry_diagnostics(hass, cloud.entry)

    assert data["aws_client"]["dynamic"] == {
        "pwsResponse": REDACTED,
        "pwsRequest": {"rcMode": "exit"},
    }
    for value in ("M4811ABC", "HomeNetwork"):
        assert value not in str(data)


def _state(data: dict, entity_id: str) -> str:
    return next(
        entity["state"]["state"]
        for entity in data["power_supply_device"]["home_assistant"]["entities"]
        if entity["state"]["entity_id"] == entity_id
    )
