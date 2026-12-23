"""The power supply and robot devices take their details from the API and shadow."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import slugify
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mydolphin_plus.common.base_entity import (
    MyDolphinPlusBaseEntity,
)
from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import (
    DATA_KEY_RSSI,
    DATA_KEY_VACUUM,
    DEFAULT_NAME,
    DOMAIN,
)
from custom_components.mydolphin_plus.common.entity_descriptions import (
    ENTITY_DESCRIPTIONS,
    MyDolphinPlusEntityDescription,
)
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)

from . import device_info_value

SERIAL = "serial"
ROBOT = {(DEFAULT_NAME, SERIAL)}
POWER_SUPPLY = {(DEFAULT_NAME, f"{SERIAL}_power_supply")}

LOGIN = {"Robot Name": "Willy"}
DETAILS = {
    **LOGIN,
    "Product Name": "99996291-PR2AU",
    "Product Description": "DOLPHIN PREMIUM 2000 AU",
}

SHADOW = {
    "systemState": {"robotType": "S4"},
    "versions": {
        "pwsVersion": {"pwsHwVersion": "00", "pwsSwVersion": "11.0004"},
        "robotVersion": {"muHwVersion": "02", "muSwVersion": "9DE1"},
    },
}


def _coordinator(
    hass: HomeAssistant,
    api_data: dict,
    aws_data: dict,
    entry: MockConfigEntry | None = None,
) -> MyDolphinPlusCoordinator:
    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = hass
    coordinator._api = SimpleNamespace(data=api_data)
    coordinator._aws_client = SimpleNamespace(data=aws_data)
    coordinator._config_manager = SimpleNamespace(
        serial_number=SERIAL,
        entry=entry,
        get_entity_name=lambda description, device_name: (
            f"{device_name} {description.name}"
        ),
    )

    return coordinator


def _description(key: str) -> MyDolphinPlusEntityDescription:
    return next(d for d in ENTITY_DESCRIPTIONS if d.key == slugify(key))


def test_devices_before_details(hass: HomeAssistant) -> None:
    """Before the details and shadow load the product and versions are unknown."""
    coordinator = _coordinator(hass, LOGIN, {})

    assert coordinator.get_device_fields()["model"] is None
    assert coordinator.get_device_fields()["model_id"] is None
    assert coordinator.get_device_fields()["sw_version"] is None
    assert coordinator.get_power_supply_device_fields()["sw_version"] is None


def test_devices_from_details(hass: HomeAssistant) -> None:
    """Each device gets its own versions; the robot links to the power supply."""
    coordinator = _coordinator(hass, DETAILS, SHADOW)

    robot = coordinator.get_device_fields()
    assert robot["identifiers"] == ROBOT
    assert robot["model"] == "DOLPHIN PREMIUM 2000 AU"
    assert robot["model_id"] == "99996291-PR2AU"
    assert robot["sw_version"] == "9DE1"
    assert robot["hw_version"] == "S4"
    assert robot["serial_number"] == SERIAL
    # The link to the power supply is set in the registry, not with the
    # deprecated via_device
    assert "via_device" not in robot

    power_supply = coordinator.get_power_supply_device_fields()
    assert power_supply["identifiers"] == POWER_SUPPLY
    assert power_supply["name"] == "Willy Power Supply"
    assert power_supply["sw_version"] == "11.0004"
    assert power_supply["model"] == "Power Supply"
    assert power_supply["hw_version"] is None


async def test_device_registry_updated(hass: HomeAssistant) -> None:
    """Devices made before the details loaded get linked and get them later."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)

    coordinator = _coordinator(hass, LOGIN, {}, entry)
    coordinator._create_power_supply_device()
    robot = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **coordinator.get_device_fields()
    )

    loaded = _coordinator(hass, DETAILS, SHADOW, entry)
    loaded._update_device_registry()
    loaded._link_robot_to_power_supply()

    power_supply = coordinator.find_device(POWER_SUPPLY)
    robot = device_registry.async_get(robot.id)

    assert robot.via_device_id == power_supply.id
    assert robot.model == "DOLPHIN PREMIUM 2000 AU"
    assert robot.model_id == "99996291-PR2AU"
    assert robot.sw_version == "9DE1"
    assert robot.hw_version == "S4"
    assert power_supply.sw_version == "11.0004"


async def test_robot_link_survives_device_info_updates(hass: HomeAssistant) -> None:
    """Re-adding the robot's entities keeps its link and logs no deprecation."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    coordinator = _coordinator(hass, DETAILS, SHADOW, entry)
    coordinator._create_power_supply_device()
    robot = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **coordinator.get_device_fields()
    )
    coordinator._link_robot_to_power_supply()

    # What the entity platform does with each entity's device info
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **coordinator.get_device_fields()
    )
    coordinator._link_robot_to_power_supply()

    power_supply = next(
        device
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        if device.identifiers == POWER_SUPPLY
    )
    assert device_registry.async_get(robot.id).via_device_id == power_supply.id


async def test_robot_link_waits_for_both_devices(hass: HomeAssistant) -> None:
    """Nothing is linked until the robot and its power supply both exist."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    coordinator = _coordinator(hass, DETAILS, SHADOW, entry)

    coordinator._link_robot_to_power_supply()
    robot = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **coordinator.get_device_fields()
    )
    coordinator._link_robot_to_power_supply()

    assert device_registry.async_get(robot.id).via_device_id is None


async def test_refresh_links_robot_to_power_supply(hass: HomeAssistant) -> None:
    """A connected refresh sets the link; nothing else does."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    coordinator = _coordinator(hass, DETAILS, SHADOW, entry)
    coordinator._create_power_supply_device()
    robot = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **coordinator.get_device_fields()
    )
    assert robot.via_device_id is None

    coordinator._api.status = ConnectivityStatus.CONNECTED
    coordinator._aws_client.status = ConnectivityStatus.CONNECTED
    coordinator._aws_down_since = None
    coordinator._reconnect_pending = False
    coordinator._reauth_in_progress = False
    # Recent enough that the refresh does not call the API or AWS
    coordinator._last_update_api = datetime.now().astimezone().timestamp()
    coordinator._last_update_ws = coordinator._last_update_api
    coordinator._set_system_status_details = lambda: None

    await coordinator._async_update_data()

    power_supply = coordinator.find_device(POWER_SUPPLY)
    assert device_registry.async_get(robot.id).via_device_id == power_supply.id


def test_power_supply_entity_keeps_its_ids(hass: HomeAssistant) -> None:
    """Moving an entity to the power supply keeps its name and unique ID."""
    coordinator = _coordinator(hass, DETAILS, SHADOW)

    rssi = MyDolphinPlusBaseEntity(_description(DATA_KEY_RSSI), coordinator)
    vacuum = MyDolphinPlusBaseEntity(_description(DATA_KEY_VACUUM), coordinator)

    assert device_info_value(rssi.device_info, "identifiers") == POWER_SUPPLY
    assert rssi.name == "Willy RSSI"
    assert rssi.unique_id == "sensor_serial_willy_rssi"
    assert device_info_value(vacuum.device_info, "identifiers") == ROBOT


async def test_find_device_only_returns_this_entrys_device(hass: HomeAssistant) -> None:
    """Another entry's device with the same identifiers is not this entry's."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN)
    other.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    robot = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=ROBOT
    )

    assert _coordinator(hass, LOGIN, {}, entry).find_device(ROBOT) == robot
    assert _coordinator(hass, LOGIN, {}, other).find_device(ROBOT) is None


def test_device_infos_match_their_fields(hass: HomeAssistant) -> None:
    """The entities' device infos carry the fields the registry is given."""
    coordinator = _coordinator(hass, DETAILS, SHADOW)

    for device_info, fields in (
        (coordinator.get_device(), coordinator.get_device_fields()),
        (
            coordinator.get_power_supply_device(),
            coordinator.get_power_supply_device_fields(),
        ),
    ):
        for key, value in fields.items():
            assert device_info_value(device_info, key) == value


async def test_no_device_info_deprecation_warnings(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """
    Creating, updating and naming devices reads no DeviceInfo like a mapping.

    Home Assistant 2026.12 logs a warning for each mapping-style read or unpack
    of a DeviceInfo. The minimum version logs nothing either way, so this guards
    current releases.
    """
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    coordinator = _coordinator(hass, DETAILS, SHADOW, entry)
    coordinator._create_power_supply_device()
    coordinator._update_device_registry()
    MyDolphinPlusBaseEntity(_description(DATA_KEY_RSSI), coordinator)
    MyDolphinPlusBaseEntity(_description(DATA_KEY_VACUUM), coordinator)

    assert "DeviceInfo" not in caplog.text
