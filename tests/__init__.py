"""Tests for the MyDolphin Plus integration."""

from typing import Any

from homeassistant.helpers.entity import DeviceInfo


def device_info_value(device_info: DeviceInfo, name: str) -> Any:
    """
    Return a field of a device info, or None when it is not set.

    DeviceInfo is a TypedDict on Home Assistant 2026.1, the minimum, and a
    dataclass from 2026.11, which deprecates reading it like a mapping in
    2026.12. Reading it here keeps the tests warning-free on both.
    """
    if isinstance(device_info, dict):
        return device_info.get(name)

    return device_info.as_dict().get(name)
