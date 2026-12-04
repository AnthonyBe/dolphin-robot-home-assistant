"""Tests for what the diagnostics download shows and hides."""

from __future__ import annotations

import time
from types import SimpleNamespace

from homeassistant.components.diagnostics import REDACTED, async_redact_data

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import TO_REDACT
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)


def _make_coordinator() -> MyDolphinPlusCoordinator:
    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator._config_manager = SimpleNamespace(
        get_debug_data=lambda: {
            "username": "someone@example.com",
            "id-token": "id-token",
            "refresh-token": "refresh-token",
            "serial-number": "S1234",
            "motor-unit-serial": "G1234",
            "last-token-fetch": 1795500000.0,
            "id-token-expires-at": 1795503600,
            "last-aws-credentials-fetch": 1795500000.0,
            "aws_credentials_expiry": 1795506600,
        }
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
    )
    coordinator._aws_down_since = time.monotonic() - 90
    coordinator._reconnect_pending = True
    coordinator._reconnection_attempts = 2
    coordinator._reauth_in_progress = False

    return coordinator


def _diagnostics() -> dict:
    return async_redact_data(_make_coordinator().get_device_debug_data(), TO_REDACT)


def test_diagnostics_hide_secrets_and_identifiers() -> None:
    """Tokens, keys, the username, serial numbers and the Wi-Fi name are hidden."""
    data = _diagnostics()

    for key in (
        "username",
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
