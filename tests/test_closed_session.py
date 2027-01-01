"""Tests that unloading at a bad moment doesn't lose the login or raise errors."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest
from aiohttp.hdrs import METH_GET, METH_POST
from pytest_homeassistant.common import MockConfigEntry

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import DOMAIN
from custom_components.mydolphin_plus.managers.config_manager import ConfigManager
from custom_components.mydolphin_plus.managers.rest_api import RestAPI

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

URL = "https://example.invalid"


async def _closed_api(hass: HomeAssistant, expires_at: float) -> RestAPI:
    """Return an API that was logged in when its web session closed."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    config_manager = ConfigManager(hass, entry)
    await config_manager.initialize({})
    await config_manager.update_tokens("id-token", "refresh-token", expires_at)

    api = RestAPI(hass, config_manager)
    await api._initialize_session()
    await api.terminate()

    return api


async def test_refreshing_the_login_keeps_it(hass: HomeAssistant) -> None:
    """The stored login is only cleared when Maytronics refuses it."""
    api = await _closed_api(hass, expires_at=0)

    assert not await api._ensure_id_token_valid()

    assert api.status == ConnectivityStatus.FAILED
    assert api._config_manager.refresh_token == "refresh-token"


@pytest.mark.parametrize("method", [METH_GET, METH_POST])
async def test_requests_fail_without_raising(hass: HomeAssistant, method: str) -> None:
    """A request counts as a failed connection, as any other error does."""
    api = await _closed_api(hass, expires_at=time.time() + 86400)

    assert await api._async_send(method, URL, {}) is None
    assert api.status == ConnectivityStatus.FAILED


async def test_optional_requests_leave_the_status(hass: HomeAssistant) -> None:
    """Data the integration can do without doesn't change the status."""
    api = await _closed_api(hass, expires_at=time.time() + 86400)

    assert await api._load_optional_data("robot details", METH_GET, URL) is None
    assert api.status == ConnectivityStatus.DISCONNECTED


async def test_fetching_aws_credentials_fails_without_raising(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The log says why, instead of showing a Python error."""
    api = await _closed_api(hass, expires_at=time.time() + 86400)

    await api._refresh_aws_credentials()

    assert api.status == ConnectivityStatus.FAILED
    assert "The web session is closed" in caplog.text


async def test_settings_cannot_be_saved_before_they_load(hass: HomeAssistant) -> None:
    """Otherwise a failed load could go unnoticed."""
    entry = MockConfigEntry(domain=DOMAIN)
    config_manager = ConfigManager(hass, entry)
    stored = {entry.entry_id: {"refresh-token": "old"}}
    await config_manager._store.async_save(stored)

    with pytest.raises(AttributeError):
        await config_manager.update_tokens("id-token", "new", 0)

    assert await config_manager._store.async_load() == stored
