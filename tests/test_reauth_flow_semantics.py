"""Tests for reauthentication flow semantics."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from homeassistant.config_entries import SOURCE_REAUTH

import custom_components.mydolphin_plus.managers.flow_manager as flow_manager_module
from custom_components.mydolphin_plus.common.connectivity_status import (
    ConnectivityStatus,
)
from custom_components.mydolphin_plus.common.consts import (
    CONF_OTP,
    INITIAL_TOKENS_KEY,
    STORAGE_DATA_ID_TOKEN,
    STORAGE_DATA_REFRESH_TOKEN,
)
from custom_components.mydolphin_plus.managers.coordinator import (
    MyDolphinPlusCoordinator,
)
from custom_components.mydolphin_plus.managers.flow_manager import (
    _FLOW_STATE_ATTR,
    IntegrationFlowManager,
)
from custom_components.mydolphin_plus.models.exceptions import (
    CognitoAuthError,
    CognitoRequestError,
    LoginError,
)


class DummyFlowHandler:
    """Minimal flow handler for reauth tests."""

    def __init__(self):
        self.source = SOURCE_REAUTH
        self._entry = object()
        self.reauth_updates = None

    def _get_reauth_entry(self):
        return self._entry

    def async_update_reload_and_abort(self, entry, data_updates=None):
        self.reauth_updates = {"entry": entry, "data_updates": data_updates}
        return {"type": "abort", "reason": "reauth_successful"}


@pytest.mark.asyncio
async def test_flow_manager_reauth_otp_updates_existing_entry(monkeypatch):
    """Reauth OTP flow should update/reload existing entry instead of create."""
    flow_handler = DummyFlowHandler()
    setattr(
        flow_handler,
        _FLOW_STATE_ATTR,
        {
            "title": "My Dolphin",
            "email": "user@example.com",
            "cognito_session": "sess",
        },
    )

    async def fake_initialize(*_args, **_kwargs):
        return None

    async def fake_respond_otp(*_args, **_kwargs):
        return {
            "IdToken": "id-token",
            "RefreshToken": "refresh-token",
            "ExpiresIn": 3600,
        }

    async def fake_profile(*_args, **_kwargs):
        return {"Sernum": "serial", "eSERNUM": "motor"}

    monkeypatch.setattr(
        flow_manager_module, "async_get_clientsession", lambda _hass: object()
    )
    monkeypatch.setattr(
        flow_manager_module.IntegrationInfo,
        "initialize",
        fake_initialize,
    )
    monkeypatch.setattr(flow_manager_module, "cognito_respond_otp", fake_respond_otp)
    monkeypatch.setattr(flow_manager_module, "fetch_user_profile", fake_profile)

    manager = IntegrationFlowManager(
        hass=SimpleNamespace(),
        flow_handler=flow_handler,
        entry=flow_handler._get_reauth_entry(),
        source=SOURCE_REAUTH,
    )

    result = await manager.async_step_otp({CONF_OTP: "123456"})

    assert result["type"] == "abort"
    assert flow_handler.reauth_updates is not None
    updates = flow_handler.reauth_updates["data_updates"]
    assert updates is not None
    assert updates[INITIAL_TOKENS_KEY][STORAGE_DATA_ID_TOKEN] == "id-token"
    assert updates[INITIAL_TOKENS_KEY][STORAGE_DATA_REFRESH_TOKEN] == "refresh-token"


@pytest.mark.asyncio
async def test_coordinator_reauth_is_started_once_for_expired_token():
    """EXPIRED_TOKEN status should trigger reauth only once."""
    calls = {"reauth": 0, "failure": 0}

    def fake_start_reauth(_hass):
        calls["reauth"] += 1

    async def fake_handle_failure():
        calls["failure"] += 1

    coordinator = MyDolphinPlusCoordinator.__new__(MyDolphinPlusCoordinator)
    coordinator._reauth_in_progress = False
    coordinator.hass = object()
    coordinator._handle_connection_failure = fake_handle_failure
    coordinator._config_manager = SimpleNamespace(
        entry_id="entry-id",
        entry=SimpleNamespace(async_start_reauth=fake_start_reauth),
    )

    await coordinator._on_api_status_changed(
        "entry-id", ConnectivityStatus.EXPIRED_TOKEN
    )
    await coordinator._on_api_status_changed(
        "entry-id", ConnectivityStatus.EXPIRED_TOKEN
    )

    assert calls["reauth"] == 1
    assert calls["failure"] == 2


class FormFlowHandler(DummyFlowHandler):
    """Flow handler that records the form shown."""

    def async_show_form(self, step_id, data_schema=None, errors=None):
        return {"type": "form", "step_id": step_id, "errors": errors}


def _otp_manager(monkeypatch, respond_otp, profile):
    flow_handler = FormFlowHandler()
    setattr(
        flow_handler,
        _FLOW_STATE_ATTR,
        {
            "title": "My Dolphin",
            "email": "user@example.com",
            "cognito_session": "sess",
        },
    )

    async def fake_initialize(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        flow_manager_module, "async_get_clientsession", lambda _hass: object()
    )
    monkeypatch.setattr(
        flow_manager_module.IntegrationInfo, "initialize", fake_initialize
    )
    monkeypatch.setattr(flow_manager_module, "cognito_respond_otp", respond_otp)
    monkeypatch.setattr(flow_manager_module, "fetch_user_profile", profile)

    manager = IntegrationFlowManager(
        hass=SimpleNamespace(),
        flow_handler=flow_handler,
        entry=flow_handler._get_reauth_entry(),
        source=SOURCE_REAUTH,
    )
    return manager, flow_handler


async def _accept_otp(*_args, **_kwargs):
    return {"IdToken": "id-token", "RefreshToken": "refresh-token"}


async def _profile_ok(*_args, **_kwargs):
    return {"Sernum": "serial", "eSERNUM": "motor"}


@pytest.mark.asyncio
async def test_profile_failure_after_accepted_otp_is_not_an_invalid_code(
    monkeypatch,
):
    """A Maytronics error after Cognito accepts the code restarts with a new code."""

    async def profile_forbidden(*_args, **_kwargs):
        raise LoginError("authenticate-user failed: HTTP 403")

    manager, flow_handler = _otp_manager(monkeypatch, _accept_otp, profile_forbidden)

    result = await manager.async_step_otp({CONF_OTP: "123456"})

    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "profile_failed"}
    assert not hasattr(flow_handler, _FLOW_STATE_ATTR)
    assert flow_handler.reauth_updates is None


@pytest.mark.asyncio
async def test_rejected_cognito_session_asks_for_a_new_code(monkeypatch):
    """When Cognito refuses the session, re-entering a code cannot work."""

    async def respond_rejected(*_args, **_kwargs):
        raise CognitoAuthError("Cognito RespondToAuthChallenge rejected")

    manager, flow_handler = _otp_manager(monkeypatch, respond_rejected, _profile_ok)

    result = await manager.async_step_otp({CONF_OTP: "123456"})

    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "otp_expired"}
    assert not hasattr(flow_handler, _FLOW_STATE_ATTR)


@pytest.mark.asyncio
async def test_cognito_transport_error_keeps_the_otp_step(monkeypatch):
    """A network error lets the user retry the same code."""

    async def respond_unreachable(*_args, **_kwargs):
        raise CognitoRequestError("Cognito request failed: timeout")

    manager, flow_handler = _otp_manager(monkeypatch, respond_unreachable, _profile_ok)

    result = await manager.async_step_otp({CONF_OTP: "123456"})

    assert result["step_id"] == "otp"
    assert result["errors"] == {"base": "cannot_connect"}
    assert hasattr(flow_handler, _FLOW_STATE_ATTR)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error_type", "expected"),
    [
        (500, "InternalErrorException", "cannot_connect"),
        (400, "TooManyRequestsException", "cannot_connect"),
        (400, "UserLambdaValidationException", "invalid_otp"),
        (400, "InvalidParameterException", "invalid_otp"),
    ],
    ids=["server-error", "throttled", "lambda-refused", "bad-request"],
)
async def test_cognito_refusal_is_not_a_connection_error(
    monkeypatch, status, error_type, expected
):
    """Only server errors and throttling are reported as a connection problem."""

    async def respond_error(*_args, **_kwargs):
        message = f"Cognito RespondToAuthChallenge returned {status}"
        raise CognitoRequestError(
            message,
            status=status,
            error_type=error_type,
        )

    manager, flow_handler = _otp_manager(monkeypatch, respond_error, _profile_ok)

    result = await manager.async_step_otp({CONF_OTP: "123456"})

    assert result["step_id"] == "otp"
    assert result["errors"] == {"base": expected}
    assert hasattr(flow_handler, _FLOW_STATE_ATTR)


@pytest.mark.asyncio
async def test_wrong_code_keeps_the_otp_step(monkeypatch):
    """A code Cognito answers without tokens is still reported as invalid."""

    async def respond_wrong(*_args, **_kwargs):
        raise LoginError("OTP rejected by Cognito")

    manager, _flow_handler = _otp_manager(monkeypatch, respond_wrong, _profile_ok)

    result = await manager.async_step_otp({CONF_OTP: "000000"})

    assert result["step_id"] == "otp"
    assert result["errors"] == {"base": "invalid_otp"}
