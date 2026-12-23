"""Tests that web sessions are reused, released and not opened after unloading."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

from awscrt import mqtt
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.mydolphin_plus.managers.coordinator as coordinator_module
from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import DOMAIN
from custom_components.mydolphin_plus.managers.aws_client import AWSClient
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)
from custom_components.mydolphin_plus.managers.rest_api import RestAPI

if TYPE_CHECKING:
    import pytest
    from homeassistant.core import HomeAssistant


def _api(hass: HomeAssistant) -> RestAPI:
    return RestAPI(hass, SimpleNamespace(entry_id="entry-id"))


async def test_reconnecting_reuses_the_session(hass: HomeAssistant) -> None:
    """Each reconnect initialises the API again but keeps its session."""
    api = _api(hass)

    await api._initialize_session()
    session = api._session
    await api._initialize_session()

    assert api._session is session
    assert not session.closed

    await api.terminate()


async def test_terminate_releases_the_session(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The session is let go without closing Home Assistant's connector."""
    api = _api(hass)
    await api._initialize_session()
    session = api._session
    connector = session.connector

    await api.terminate()

    assert session.closed
    assert not connector.closed
    assert api._session is None
    # Home Assistant logs this when an integration closes a session it was given
    assert "closes the Home Assistant" not in caplog.text

    # Unloading before the API ever connected
    await api.terminate()

    # Setting up again gets a working session
    await api._initialize_session()
    assert not api._session.closed
    await api.terminate()


async def test_unloading_cancels_a_waiting_reconnect(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retry that wakes up after the entry unloaded does not log in."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    logins = 0

    async def login() -> None:
        nonlocal logins
        logins += 1

    closed = []

    async def close_api() -> None:
        closed.append("api")

    async def close_aws() -> None:
        closed.append("aws")

    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = hass
    coordinator._config_manager = SimpleNamespace(entry_id=entry.entry_id)
    coordinator._api = SimpleNamespace(initialize=login, terminate=close_api)
    coordinator._aws_client = SimpleNamespace(close=close_aws, terminate=close_aws)
    coordinator._mqtt_debouncer = Mock()
    coordinator._reconnection_attempts = 0
    coordinator._is_terminated = False

    async def wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr(coordinator_module, "sleep", wait)
    await coordinator._reconnect()
    assert logins == 1

    async def unloaded_while_waiting(_seconds: float) -> None:
        await coordinator.terminate()

    closed.clear()
    monkeypatch.setattr(coordinator_module, "sleep", unloaded_while_waiting)
    await coordinator._reconnect()
    assert logins == 1
    assert closed == ["aws", "aws", "api"]
    # A refresh already scheduled would run after the unload
    coordinator._mqtt_debouncer.async_shutdown.assert_called_once_with()


async def test_unloading_during_startup_cancels_the_connection(
    hass: HomeAssistant,
) -> None:
    """An entry unloaded before Home Assistant has started never connects."""
    started = []

    async def initialize() -> None:
        started.append(True)

    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = hass
    coordinator.initialize = initialize
    coordinator._is_terminated = False

    await coordinator.on_home_assistant_start(None)
    assert started == [True]

    coordinator._is_terminated = True
    await coordinator.on_home_assistant_start(None)
    assert started == [True]


async def test_unloading_during_login_opens_no_connection(
    hass: HomeAssistant,
) -> None:
    """Web requests still running at the unload don't lead to a connection."""
    connected = []
    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator.hass = hass
    coordinator._config_manager = SimpleNamespace(entry_id="entry-id")
    coordinator._is_terminated = False

    async def unloaded_while_loading() -> None:
        coordinator._is_terminated = True

    async def update_api_data(_data: dict) -> None:
        return None

    async def connect() -> None:
        connected.append(True)

    coordinator._api = SimpleNamespace(data={}, update=unloaded_while_loading)
    coordinator._aws_client = SimpleNamespace(
        update_api_data=update_api_data, initialize=connect
    )

    await coordinator._on_api_status_changed("entry-id", ConnectivityStatus.CONNECTED)

    assert connected == []


async def test_closing_while_the_client_loads(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client closed before it connects never does."""
    client = AWSClient(
        hass,
        SimpleNamespace(entry_id="entry-id", motor_unit_serial="MOTOR1"),
        lambda: None,
    )
    connected = []

    async def closed_while_loading() -> bytes:
        await client.close()
        return b""

    monkeypatch.setattr(client, "_get_certificate", closed_while_loading)
    monkeypatch.setattr(
        client,
        "_get_client",
        lambda *_args: SimpleNamespace(connect=lambda: connected.append(True)),
    )

    await client.initialize()

    assert connected == []


async def test_closing_while_connecting(hass: HomeAssistant) -> None:
    """A connection that completes after closing is dropped straight away."""
    client = AWSClient(hass, SimpleNamespace(entry_id="entry-id"), lambda: None)
    dropped = []
    await client.close()

    client._on_connection_success(
        SimpleNamespace(disconnect=lambda: dropped.append(True)),
        mqtt.OnConnectionSuccessData(),
    )

    assert dropped == [True]
    assert client.status == ConnectivityStatus.DISCONNECTED
