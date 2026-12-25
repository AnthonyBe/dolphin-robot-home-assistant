"""Tests that entities keep their IDs when the robot is removed and added again."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.mydolphin_plus.common.consts import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .cloud import Cloud

RSSI = "sensor_serial1_willy_rssi"


def _entity_ids(hass: HomeAssistant, cloud: Cloud) -> dict[str, str]:
    """Return every entity's ID by its unique ID."""
    entries = er.async_entries_for_config_entry(
        er.async_get(hass), cloud.entry.entry_id
    )
    return {entry.unique_id: entry.entity_id for entry in entries}


def _pick_areas(hass: HomeAssistant, cloud: Cloud) -> None:
    """Put each device in an area, as the end of the setup dialog can."""
    area = ar.async_get(hass).async_get_or_create("Garden")
    registry = dr.async_get(hass)

    for device in dr.async_entries_for_config_entry(registry, cloud.entry.entry_id):
        registry.async_update_device(device.id, area_id=area.id)


async def _automatic_ids(
    hass: HomeAssistant, cloud: Cloud, hass_ws_client: Any
) -> dict[str, str]:
    """Return the IDs that dialog would give the entities, by unique ID."""
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    entity_ids = _entity_ids(hass, cloud)

    await client.send_json_auto_id(
        {
            "type": "config/entity_registry/get_automatic_entity_ids",
            "entity_ids": list(entity_ids.values()),
        }
    )
    response = await client.receive_json()
    assert response["success"]

    return {
        unique_id: response["result"][entity_id]
        for unique_id, entity_id in entity_ids.items()
    }


async def _remove(hass: HomeAssistant, cloud: Cloud) -> None:
    """Remove the robot from Home Assistant."""
    await hass.config_entries.async_remove(cloud.entry.entry_id)
    await hass.async_block_till_done()
    assert not _entity_ids(hass, cloud)


async def _add_again(hass: HomeAssistant, cloud: Cloud) -> None:
    """Remove the robot and set it up again."""
    await _remove(hass, cloud)
    cloud.add_entry()
    await cloud.set_up()


@pytest.fixture
async def old_ids(hass: HomeAssistant, cloud: Cloud) -> dict[str, str]:
    """Set up a robot with changed entity IDs, remove it, and add it again."""
    await cloud.set_up()
    registry = er.async_get(hass)

    for entity_id in _entity_ids(hass, cloud).values():
        domain, name = entity_id.split(".")
        registry.async_update_entity(entity_id, new_entity_id=f"{domain}.old_{name}")

    ids = _entity_ids(hass, cloud)
    await _add_again(hass, cloud)

    return ids


async def test_ids_survive_the_setup_dialog(
    hass: HomeAssistant, cloud: Cloud, old_ids: dict[str, str], hass_ws_client: Any
) -> None:
    """Picking an area for a device while adding it renames no entity."""
    assert _entity_ids(hass, cloud) == old_ids

    _pick_areas(hass, cloud)

    assert await _automatic_ids(hass, cloud, hass_ws_client) == old_ids


@pytest.mark.skipif(
    not hasattr(er.EntityRegistry, "async_regenerate_entity_id"),
    reason="Older versions keep the suggested IDs",
)
async def test_ids_can_be_recreated_later(
    hass: HomeAssistant, cloud: Cloud, old_ids: dict[str, str], hass_ws_client: Any
) -> None:
    """After a restart, Home Assistant can recreate the IDs from the names again."""
    await hass.config_entries.async_reload(cloud.entry.entry_id)
    await cloud.settle()
    assert _entity_ids(hass, cloud) == old_ids

    _pick_areas(hass, cloud)
    automatic = await _automatic_ids(hass, cloud, hass_ws_client)

    assert not set(automatic.values()) & set(old_ids.values())


async def test_disabled_entity_keeps_its_id(
    hass: HomeAssistant, cloud: Cloud, hass_ws_client: Any
) -> None:
    """An entity the user disabled comes back disabled, with its ID."""
    await cloud.set_up()
    registry = er.async_get(hass)
    rssi = registry.async_get_entity_id("sensor", DOMAIN, RSSI)
    registry.async_update_entity(
        rssi,
        new_entity_id="sensor.old_rssi",
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    await _add_again(hass, cloud)

    _pick_areas(hass, cloud)
    automatic = await _automatic_ids(hass, cloud, hass_ws_client)

    assert automatic[RSSI] == "sensor.old_rssi"
    assert registry.async_get("sensor.old_rssi").disabled


async def test_old_id_taken_by_another_entity(
    hass: HomeAssistant, cloud: Cloud
) -> None:
    """An entity whose old ID is in use gets one of its own."""
    await cloud.set_up()
    registry = er.async_get(hass)
    old_id = registry.async_get_entity_id("sensor", DOMAIN, RSSI)
    await _remove(hass, cloud)
    other = registry.async_get_or_create(
        "sensor", "other", "1", suggested_object_id=old_id.split(".")[1]
    )
    assert other.entity_id == old_id

    cloud.add_entry()
    await cloud.set_up()

    assert registry.async_get(old_id).platform == "other"
    assert _entity_ids(hass, cloud)[RSSI] not in (None, old_id)


async def test_new_robot_suggests_no_ids(hass: HomeAssistant, cloud: Cloud) -> None:
    """Home Assistant picks the IDs of a robot it hasn't seen before."""
    await cloud.set_up()

    entries = er.async_entries_for_config_entry(
        er.async_get(hass), cloud.entry.entry_id
    )

    assert entries
    assert [entry.suggested_object_id for entry in entries] == [None] * len(entries)
