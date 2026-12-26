"""Tests for the MyDolphin Plus integration."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.helpers.entity import DeviceInfo


def device_info_value(device_info: DeviceInfo, name: str) -> Any:
    """Return a field of a device info, or None when it is not set."""
    return device_info.as_dict().get(name)
