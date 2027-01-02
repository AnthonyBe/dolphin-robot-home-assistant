"""Tokens, AWS credentials and identifiers stay out of the log."""

import logging
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from aiohttp import ClientResponseError
from homeassistant.components.diagnostics import REDACTED
from pytest_homeassistant.common import MockConfigEntry
from yarl import URL

from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import (
    AUTHENTICATE_USER_URL,
    DOMAIN,
    DYNAMIC_CONTENT_SERIAL_NUMBER,
    ROBOT_FEATURES_URL,
)
from custom_components.mydolphin_plus.common.redaction import redact, redact_data
from custom_components.mydolphin_plus.managers.aws_client import AWSClient
from custom_components.mydolphin_plus.managers.config_manager import ConfigManager
from custom_components.mydolphin_plus.managers.rest_api import RestAPI
from custom_components.mydolphin_plus.models.exceptions import CommandNotSentError

from .cloud import DYNAMIC_TOPIC, MOTOR, PWS_RESPONSE, SERIAL, SHADOW_TOPIC, _done

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .cloud import Cloud

SECRETS = {
    "id-token": "secret-id-token",
    "refresh-token": "secret-refresh-token",
    "Token": "secret-aws-session-token",
    "AccessKeyId": "secret-access-key-id",
    "SecretAccessKey": "secret-access-key",
    # From before the login code replaced the password
    "api-token": "secret-api-token",
    "aws-token": "secret-aws-token",
    "aws-token-encrypted-key": "secret-encrypted-key",
}


def _integration_log(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.mydolphin_plus")
    )


async def test_config_manager_logs_no_tokens(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Loading and saving the stored config logs no tokens."""
    caplog.set_level(logging.DEBUG)

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    config_manager = ConfigManager(hass, entry)
    await config_manager._store.async_save({entry.entry_id: dict(SECRETS)})

    await config_manager._load()
    await config_manager.update_tokens("new-secret-id-token", None, 0)

    log = _integration_log(caplog)
    assert "loaded:" in log
    assert "Storing config data" in log
    assert "secret" not in log


async def test_rest_api_logs_no_credentials(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The API data debug line logs no AWS credentials."""
    caplog.set_level(logging.DEBUG)

    async def succeed() -> bool:
        return True

    async def do_nothing() -> None:
        return None

    api = RestAPI(None, None)
    api._status = ConnectivityStatus.CONNECTED
    api.data.update(SECRETS)
    monkeypatch.setattr(api, "_ensure_id_token_valid", succeed)
    monkeypatch.setattr(api, "_authenticate_user", succeed)
    monkeypatch.setattr(api, "_load_robot_details", do_nothing)
    monkeypatch.setattr(api, "_load_clean_modes", do_nothing)
    monkeypatch.setattr(api, "_async_dispatcher_send", lambda *_args: None)
    api._config_manager = type("ConfigManager", (), {"entry_id": "entry-id"})()

    await api.update()

    log = _integration_log(caplog)
    assert "API Data updated" in log
    assert "secret" not in log


async def test_aws_client_logs_no_credentials(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Starting the AWS IoT client logs no AWS credentials."""
    caplog.set_level(logging.DEBUG)

    class StopBeforeConnectingError(Exception):
        """Ends initialize() before it connects."""

    async def stop() -> None:
        raise StopBeforeConnectingError

    config_manager = type(
        "ConfigManager", (), {"entry_id": "entry-id", "motor_unit_serial": "unit"}
    )()
    client = AWSClient(hass, config_manager, lambda: None)
    client._api_data = dict(SECRETS)
    monkeypatch.setattr(client, "_get_certificate", stop)
    monkeypatch.setattr(client, "_set_status", lambda *_args: None)

    await client.initialize()

    log = _integration_log(caplog)
    assert "AWS IAM Credentials" in log
    assert "secret" not in log


async def test_nothing_identifies_the_robot_or_network(
    hass: HomeAssistant, cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """No log line shows the serial numbers or the Wi-Fi name, at any level."""
    caplog.set_level(logging.DEBUG)
    network = "HomeNetwork"
    cloud.shadow["wifi"] = {"netName": network}
    # The M700 is asked for its temperature, with both serial numbers
    cloud.answer("M700")
    await cloud.set_up()

    client = cloud.robot.client
    topic = f"{SHADOW_TOPIC}/update"
    rejected = {"message": f"{MOTOR} refused", "wifi": {"netName": network}}
    cloud.robot._send(f"{topic}/rejected", rejected)
    # Without a timestamp, handling the message fails
    cloud.robot._send(f"{topic}/accepted", {"state": {"reported": cloud.shadow}})
    unreadable = f'{{"netName": "{network}", "sn": "{MOTOR}'.encode()
    client._message_callback(
        f"{topic}/accepted", unreadable, dup=False, qos=0, retain=False
    )
    cloud.robot._send(DYNAMIC_TOPIC, PWS_RESPONSE)
    client._on_publish_completed(_done({"packet_id": 1}))
    client._on_resubscribe_complete(_done({"topics": [(topic, None)]}))
    status = client._status
    client._status = ConnectivityStatus.FAILED
    with pytest.raises(CommandNotSentError, match="not connected") as not_connected:
        client._publish(topic, {DYNAMIC_CONTENT_SERIAL_NUMBER: SERIAL})
    client._status = status
    with patch.object(cloud.robot, "publish", side_effect=OSError(f"{MOTOR} gone")):
        await client.update()
    entity = hass.data["entity_components"]["sensor"].get_entity(
        "sensor.willy_power_supply_willy_network_name"
    )
    entity._local_coordinator.get_data = None
    entity._handle_coordinator_update()

    log = _integration_log(caplog)
    for line in (
        "Data for sensor.",
        "Rejected message for",
        "Callback parsing failed",
        "unreadable bytes",
        "Dynamic payload:",
        "Published message to",
        "Published message #1",
        "Server rejected resubscribe",
        "Could not send message",
        "Failed to update sensor.",
    ):
        assert line in log
    for value in (MOTOR, SERIAL, network, "M4811ABC"):
        assert value.lower() not in log.lower()
        assert value.lower() not in str(not_connected.value).lower()


async def test_alerts_hide_identifiers(
    cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """A message from Maytronics is logged without what identifies the user."""
    await cloud.set_up()
    reply = {"Alert": f"{SERIAL} and {MOTOR} are not ME@example.com's", "Data": {}}
    cloud.web.clear_requests()
    cloud.web.request("get", ROBOT_FEATURES_URL, json={**reply, "Status": "0"})
    cloud.web.request("post", AUTHENTICATE_USER_URL, json=reply)

    api = cloud.entry.runtime_data._api
    await api._load_clean_modes()
    await api._authenticate_user()

    alert = f"Alert: {REDACTED} and {REDACTED} are not {REDACTED}'s"
    log = _integration_log(caplog)
    assert f"Failed to load robot features, {alert}" in log
    assert f"authenticate-user empty data, {alert}" in log


def test_redact_identifiers() -> None:
    """Overlapping, missing and unexpected identifiers are handled."""
    assert redact("a/ABC12345/b", ("abc12", "ABC12345", None)) == f"a/{REDACTED}/b"
    assert redact({"n": 12345}, (12345,)) == f"{{'n': {REDACTED}}}"
    assert redact("text", (None, "")) == "text"


def test_redact_network_name() -> None:
    """
    The Wi-Fi name is hidden under any key, and in lists.

    A network can be called "all", which is also a clean mode, so other text that
    contains it stays readable.
    """
    data = {"new": "all", "list": ["all", 1], "mode": "overall", "all": None}

    assert redact_data(data, (), "all") == {
        "new": REDACTED,
        "list": [REDACTED, 1],
        "mode": "overall",
        "all": None,
    }
    assert redact_data(data, (), None) == data


def test_redact_unlabelled_lists() -> None:
    """A dynamic message's plain list is hidden, even without a type."""
    assert redact_data({"content": ["Network"]}, ()) == {"content": REDACTED}
    assert redact_data({"content": {"rcMode": "exit"}}, ()) == {
        "content": {"rcMode": "exit"}
    }


async def test_unexpected_wifi_data_can_be_logged(
    cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """Wi-Fi data in an unknown form doesn't stop messages being logged."""
    caplog.set_level(logging.DEBUG)
    await cloud.set_up()
    client = cloud.robot.client

    for wifi in ("text", None, {"netName": 5}):
        client.data["wifi"] = wifi
        assert client.network_name is None
        cloud.robot._send(DYNAMIC_TOPIC, {"type": "other", "content": {"a": 1}})

    assert _integration_log(caplog).count("Dynamic payload:") >= 3


async def test_unreadable_message_is_skipped(
    cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """A message that isn't valid text is logged, and raises nothing."""
    await cloud.set_up()

    cloud.robot.client._message_callback(
        f"{SHADOW_TOPIC}/update/accepted", b"\xff\xfe", dup=False, qos=0, retain=False
    )

    assert "2 unreadable bytes" in _integration_log(caplog)


async def test_failed_request_logs_no_serial_number(
    cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """The robot features address contains the serial number, so it isn't logged."""
    await cloud.set_up()
    request = MagicMock(real_url=URL(ROBOT_FEATURES_URL) % {"Sernum": SERIAL})
    error = ClientResponseError(request, (), status=500, message="Server Error")
    assert SERIAL in str(error)

    api = cloud.entry.runtime_data._api
    with patch.object(api, "_session", MagicMock()) as session:
        session.request.side_effect = error
        await api._load_clean_modes()

    log = _integration_log(caplog)
    assert "Failed to load robot features, HTTP Status: Server Error (500)" in log
    assert SERIAL.lower() not in log.lower()
