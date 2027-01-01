import logging
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    RemoteEntity,
    RemoteService,
    RemoteServiceArgument,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, SERVICE_TURN_OFF, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .common.base_entity import MyDolphinPlusBaseEntity, async_setup_entities
from .common.consts import ATTR_ATTRIBUTES, ATTR_IS_ON, SIGNAL_DEVICE_NEW
from .common.entity_descriptions import MyDolphinPlusRemoteEntityDescription
from .common.joystick_direction import JoystickDirection
from .managers.coordinator import MyDolphinPlusCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    @callback
    def _async_device_new(entry_id: str) -> None:
        if entry.entry_id != entry_id:
            return

        async_setup_entities(
            hass,
            entry,
            Platform.REMOTE,
            MyDolphinPlusRemoteEntity,
            async_add_entities,
        )

    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_DEVICE_NEW, _async_device_new)
    )


class MyDolphinPlusRemoteEntity(MyDolphinPlusBaseEntity, RemoteEntity):
    """Representation of a sensor."""

    def __init__(
        self,
        entity_description: MyDolphinPlusRemoteEntityDescription,
        coordinator: MyDolphinPlusCoordinator,
    ) -> None:
        super().__init__(entity_description, coordinator)

        # The unique ID comes from the description's name, which is empty, so name
        # the entity here to keep its ID, settings and history
        name = coordinator.config_manager.get_translation(
            Platform.REMOTE,
            entity_description.translation_key or entity_description.key,
            CONF_NAME,
        )
        if name:
            self._attr_name = f"{self._attr_name} {name}"

        self._attr_activity_list = entity_description.activity_list
        self._attr_supported_features = entity_description.features

    async def async_turn_on(self, activity: str | None = None, **kwargs: Any) -> None:
        """Send the power on command."""
        if activity is None:
            activity = JoystickDirection.STOP

        await self.async_execute_device_action(RemoteService.SEND_COMMAND, activity)

    async def async_turn_off(self, activity: str | None = None, **kwargs: Any) -> None:
        """Send the power on command."""
        await self.async_execute_device_action(SERVICE_TURN_OFF)

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send commands to a device."""
        for command_item in command:
            await self.async_execute_device_action(
                RemoteService.SEND_COMMAND, command_item
            )

    def update_component(self, data: dict[str, Any] | None) -> None:
        """Fetch new state parameters for the sensor."""
        if data is not None:
            is_on = data.get(ATTR_IS_ON)
            attributes = data.get(ATTR_ATTRIBUTES) or {}

            self._attr_is_on = is_on
            self._attr_current_activity = attributes.get(RemoteServiceArgument.ACTIVITY)
            self._attr_extra_state_attributes = attributes

        else:
            self._attr_is_on = None
            self._attr_current_activity = None
            self._attr_extra_state_attributes = {}
