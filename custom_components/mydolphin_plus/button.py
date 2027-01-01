import logging
from abc import ABC
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonService
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .common.base_entity import MyDolphinPlusBaseEntity, async_setup_entities
from .common.consts import ATTR_ATTRIBUTES, SIGNAL_DEVICE_NEW
from .common.entity_descriptions import MyDolphinPlusButtonEntityDescription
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
            Platform.BUTTON,
            MyDolphinPlusButtonEntity,
            async_add_entities,
        )

    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_DEVICE_NEW, _async_device_new)
    )


class MyDolphinPlusButtonEntity(MyDolphinPlusBaseEntity, ButtonEntity, ABC):
    """Representation of a button."""

    def __init__(
        self,
        entity_description: MyDolphinPlusButtonEntityDescription,
        coordinator: MyDolphinPlusCoordinator,
    ) -> None:
        super().__init__(entity_description, coordinator)

    async def async_press(self) -> None:
        """Handle the button press."""
        await self.async_execute_device_action(ButtonService.PRESS)

    def update_component(self, data: dict[str, Any] | None) -> None:
        """Fetch new state parameters for the button."""
        if data is not None:
            attributes = data.get(ATTR_ATTRIBUTES) or {}

            self._attr_extra_state_attributes = attributes
