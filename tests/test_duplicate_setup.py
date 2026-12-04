"""Tests that one robot can't be set up twice."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryError
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.mydolphin_plus as integration
import custom_components.mydolphin_plus.managers.flow_manager as flow_manager_module
from custom_components.mydolphin_plus.common.consts import CONF_OTP, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

SERIAL = "SERIAL1"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@pytest.fixture
def login_calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Replace the Maytronics login calls and count the login codes sent."""
    calls = {"codes_sent": 0}

    async def fake_initiate_auth(*_args: Any, **_kwargs: Any) -> dict:
        calls["codes_sent"] += 1
        return {"Session": "session"}

    async def fake_respond_otp(*_args: Any, **_kwargs: Any) -> dict:
        return {"IdToken": "id-token", "RefreshToken": "refresh", "ExpiresIn": 3600}

    async def fake_profile(*_args: Any, **_kwargs: Any) -> dict:
        return {"Sernum": SERIAL, "eSERNUM": "MOTOR1"}

    async def fake_initialize(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def fake_setup_entry(*_args: Any, **_kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(
        flow_manager_module, "cognito_initiate_auth", fake_initiate_auth
    )
    monkeypatch.setattr(flow_manager_module, "cognito_respond_otp", fake_respond_otp)
    monkeypatch.setattr(flow_manager_module, "fetch_user_profile", fake_profile)
    monkeypatch.setattr(
        flow_manager_module.IntegrationInfo, "initialize", fake_initialize
    )
    monkeypatch.setattr(integration, "async_setup_entry", fake_setup_entry)

    return calls


async def _log_in(hass: HomeAssistant, email: str) -> dict:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: email}
    )
    if result["type"] is not FlowResultType.FORM:
        return result

    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_OTP: "123456"}
    )


async def test_new_entry_gets_the_serial_as_unique_id(
    hass: HomeAssistant, login_calls: dict[str, int]
) -> None:
    """A robot set up for the first time is created with its serial as ID."""
    result = await _log_in(hass, "user@example.com")

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == SERIAL
    assert login_calls["codes_sent"] == 1


async def test_same_account_stops_before_sending_a_code(
    hass: HomeAssistant, login_calls: dict[str, int]
) -> None:
    """An account that is already set up aborts without a login code."""
    MockConfigEntry(
        domain=DOMAIN, data={CONF_USERNAME: "user@example.com"}
    ).add_to_hass(hass)

    result = await _log_in(hass, "User@Example.com")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert login_calls["codes_sent"] == 0


@pytest.mark.usefixtures("login_calls")
async def test_same_robot_under_another_account_aborts(hass: HomeAssistant) -> None:
    """A robot that is already set up aborts after login, whatever the email."""
    MockConfigEntry(
        domain=DOMAIN, unique_id=SERIAL, data={CONF_USERNAME: "other@example.com"}
    ).add_to_hass(hass)

    result = await _log_in(hass, "user@example.com")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_existing_entry_claims_its_robot(hass: HomeAssistant) -> None:
    """An entry from an older version gets its robot's serial as unique ID."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    integration._claim_robot(hass, entry, SERIAL)

    assert entry.unique_id == SERIAL


async def test_second_entry_for_a_robot_is_refused(hass: HomeAssistant) -> None:
    """A second entry for a claimed robot fails, naming the entry that has it."""
    MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, title="Poolbot").add_to_hass(hass)
    duplicate = MockConfigEntry(domain=DOMAIN)
    duplicate.add_to_hass(hass)

    with pytest.raises(ConfigEntryError) as raised:
        integration._claim_robot(hass, duplicate, SERIAL)

    assert raised.value.translation_key == "robot_already_set_up"
    assert raised.value.translation_placeholders == {"title": "Poolbot"}
    assert duplicate.unique_id is None


async def test_entry_without_a_serial_is_left_alone(hass: HomeAssistant) -> None:
    """Before the first login stores the serial, there is nothing to claim."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    integration._claim_robot(hass, entry, None)

    assert entry.unique_id is None


async def test_setup_refuses_a_duplicate_entry(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Setup lets the refusal through instead of logging it and returning False."""

    class FakeConfigManager:
        is_initialized = True
        serial_number = SERIAL

        def __init__(self, *_args: Any) -> None:
            pass

        async def initialize(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(integration, "ConfigManager", FakeConfigManager)
    MockConfigEntry(domain=DOMAIN, unique_id=SERIAL).add_to_hass(hass)
    duplicate = MockConfigEntry(domain=DOMAIN)
    duplicate.add_to_hass(hass)

    with pytest.raises(ConfigEntryError):
        await integration.async_setup_entry(hass, duplicate)
