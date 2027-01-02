import logging
import sys
from typing import Any

from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import ATTR_STATE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from ..managers.config_manager import ConfigManager
from ..managers.coordinator import (
    MyDolphinPlusConfigEntry,
    MyDolphinPlusCoordinator,
)
from ..models.exceptions import CommandNotSentError
from .consts import ATTR_ACTIONS, DATA_ROBOT_FAMILY, DOMAIN, TO_REDACT_ENTITIES
from .entity_descriptions import MyDolphinPlusEntityDescription, get_entity_descriptions
from .robot_family import RobotFamily

_LOGGER = logging.getLogger(__name__)


def async_setup_entities(
    _hass: HomeAssistant,
    entry: MyDolphinPlusConfigEntry,
    platform: Platform,
    entity_type: type[MyDolphinPlusBaseEntity],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    try:
        coordinator = entry.runtime_data

        robot_family_str = coordinator.api_data.get(DATA_ROBOT_FAMILY)
        robot_family = RobotFamily.from_string(robot_family_str)

        entity_descriptions = get_entity_descriptions(platform, robot_family)

        entities = [
            entity_type(entity_description, coordinator)
            for entity_description in entity_descriptions
        ]

        _LOGGER.debug(f"Setting up {platform} entities: {entities}")

        async_add_entities(entities, True)

    except Exception as ex:
        exc_type, exc_obj, tb = sys.exc_info()
        line_number = tb.tb_lineno if tb else None

        _LOGGER.error(
            f"Failed to initialize {platform}, Error: {ex}, Line: {line_number}"
        )


class MyDolphinPlusBaseEntity(CoordinatorEntity[MyDolphinPlusCoordinator]):
    def __init__(
        self,
        entity_description: MyDolphinPlusEntityDescription,
        coordinator: MyDolphinPlusCoordinator,
    ) -> None:
        super().__init__(coordinator)

        device_fields = coordinator.get_device_fields()
        serial_number = list(device_fields["identifiers"])[0][1]

        entity_name = coordinator.config_manager.get_entity_name(
            entity_description, device_fields["name"]
        )

        slugify_name = slugify(entity_name)

        unique_id = slugify(
            f"{entity_description.platform}_{serial_number}_{slugify_name}"
        )

        self.entity_description = entity_description
        self._local_entity_description = entity_description

        # Name and unique ID still come from the robot, so moving an entity to
        # the power supply device keeps its entity ID and history
        if entity_description.power_supply:
            device_info = coordinator.get_power_supply_device()
        else:
            device_info = coordinator.get_device()

        self._attr_device_info = device_info
        self._attr_name = entity_name
        self._attr_unique_id = unique_id

        # Home Assistant gives a removed entity its old ID back when it is added
        # again, but picking an area for its device in the last step of the setup
        # then changes it. Suggesting the old ID prevents that, unless the user
        # has named the entity, as a name takes priority. The suggestion is
        # dropped when the entity next loads, so the IDs can still be recreated
        # later
        removed = er.async_get(coordinator.hass).deleted_entities.get(
            (entity_description.platform, DOMAIN, unique_id)
        )

        if removed is not None:
            self.entity_id = removed.entity_id

        self._data: dict[str, Any] = {}
        self._last_available: bool | None = None

    @property
    def _local_coordinator(self) -> MyDolphinPlusCoordinator:
        return self.coordinator

    @property
    def config_manager(self) -> ConfigManager:
        return self._local_coordinator.config_manager

    @property
    def robot_name(self) -> str:
        robot_name = self._local_coordinator.robot_name

        return robot_name

    @property
    def data(self) -> dict[str, Any] | None:
        return self._data

    @property
    def available(self) -> bool:
        """Return False while the power supply or the cloud is out of reach."""
        if not super().available:
            return False

        if self._local_entity_description.available_disconnected:
            return True

        if not self._local_coordinator.is_state_current:
            return False

        return (
            self._local_entity_description.available_offline
            or self._local_coordinator.is_power_supply_online
        )

    async def async_execute_device_action(self, key: str, *kwargs: Any) -> None:
        if not self._local_coordinator.is_cloud_connected:
            raise self._command_not_sent()

        # AWS would hold the command until the robot comes back, so fail now
        if not self._local_coordinator.is_power_supply_online:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="robot_offline",
            )

        async_device_action = self._local_coordinator.get_device_action(
            self.entity_description, key
        )

        try:
            await async_device_action(self.entity_description, *kwargs)
        except CommandNotSentError as err:
            _LOGGER.warning(str(err))
            raise self._command_not_sent() from err

        await self.coordinator.async_request_refresh()

    @staticmethod
    def _command_not_sent() -> HomeAssistantError:
        return HomeAssistantError(
            translation_domain=DOMAIN, translation_key="cloud_disconnected"
        )

    def update_component(self, data: dict[str, Any] | None) -> None:
        pass

    def get_translation(self, key: str) -> str | None:
        data = self.config_manager.get_translation(
            self._local_entity_description.platform, self.entity_description.key, key
        )

        return data

    def _handle_coordinator_update(self) -> None:
        """Fetch new state parameters for the sensor."""
        try:
            new_data = self._local_coordinator.get_data(self.entity_description)

            # The robot can go offline without any of this entity's data changing
            available = self.available

            # The robot's details have not loaded yet, so there is no state to
            # show; only a change in availability is worth writing
            if new_data is None:
                if self._last_available != available:
                    self._last_available = available
                    self.async_write_ha_state()

                return

            if self._data != new_data or self._last_available != available:
                self._last_available = available

                data_for_log = {
                    key: new_data[key] for key in new_data if key != ATTR_ACTIONS
                }

                if self.translation_key in TO_REDACT_ENTITIES:
                    data_for_log[ATTR_STATE] = REDACTED

                # Not the unique ID, which contains the robot's serial number
                _LOGGER.debug(f"Data for {self.entity_id}: {data_for_log}")

                self.update_component(new_data)

                self._data = new_data

                self.async_write_ha_state()

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            _LOGGER.error(
                f"Failed to update {self.entity_id}, Error: {ex}, Line: {line_number}"
            )
