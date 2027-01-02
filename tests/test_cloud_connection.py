"""Starting without the cloud, and losing it while running."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future
from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from awscrt import mqtt
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.mydolphin_plus.common.consts import AUTHENTICATE_USER_URL
from custom_components.mydolphin_plus.managers.rest_api import RestAPI

if TYPE_CHECKING:
    from collections.abc import Generator

    from .cloud import Cloud

VACUUM = "vacuum.willy"
LED = "light.willy_led"
AWS_BROKER = "binary_sensor.willy_power_supply_willy_aws_broker"
POWER_SUPPLY = "binary_sensor.willy_power_supply_connection"


@pytest.fixture(autouse=True)
def waits() -> Generator[AsyncMock]:
    """Skip the wait before each retry, which is real time."""
    with patch(
        "custom_components.mydolphin_plus.managers.coordinator.sleep", AsyncMock()
    ) as sleep:
        yield sleep


async def pass_time(cloud: Cloud, minutes: int) -> None:
    """Let polls run for some minutes."""
    for _ in range(minutes * 2):
        cloud.freezer.tick(timedelta(seconds=31))
        async_fire_time_changed(cloud.hass)
        # The retry is a background task
        await cloud.hass.async_block_till_done(wait_background_tasks=True)


async def pass_polls(cloud: Cloud, polls: int) -> None:
    """Let polls run while the setup is still waiting."""
    for _ in range(polls):
        cloud.freezer.tick(timedelta(seconds=31))
        async_fire_time_changed(cloud.hass)
        for _ in range(20):
            await asyncio.sleep(0)


def go_down(cloud: Cloud, status: int = 503) -> None:
    """Make every login fail."""
    cloud.web.clear_requests()
    cloud.web.post(AUTHENTICATE_USER_URL, status=status)


async def drop(cloud: Cloud) -> None:
    """Lose the connection, and fail to get it back."""
    go_down(cloud)
    cloud.robot.client._on_connection_interrupted(cloud.robot, "gone")
    await cloud.hass.async_block_till_done(wait_background_tasks=True)


def state(cloud: Cloud, entity_id: str) -> str:
    """Return an entity's state."""
    return cloud.hass.states.get(entity_id).state


async def command(cloud: Cloud, domain: str, service: str, entity_id: str) -> None:
    """Call an action on an entity."""
    await cloud.hass.services.async_call(
        domain, service, {"entity_id": entity_id}, blocking=True
    )


@pytest.mark.parametrize("status", [503, 404])
async def test_keeps_trying_after_a_start_without_the_cloud(
    cloud: Cloud, waits: AsyncMock, status: int
) -> None:
    """
    The robot appears once the cloud is back, however long that takes.

    Nothing tried again after the second failure, as Home Assistant didn't poll
    an integration without entities.
    """
    go_down(cloud, status)
    await cloud.set_up()
    await pass_time(cloud, minutes=30)
    assert waits.await_count > 3
    assert cloud.hass.states.get(VACUUM) is None

    cloud.answer()
    await pass_time(cloud, minutes=5)

    assert state(cloud, VACUUM) == "docked"


async def test_stops_trying_once_unloaded(cloud: Cloud, waits: AsyncMock) -> None:
    """An unloaded integration doesn't log in again."""
    go_down(cloud)
    await cloud.set_up()

    assert await cloud.hass.config_entries.async_unload(cloud.entry.entry_id)
    await cloud.hass.async_block_till_done(wait_background_tasks=True)
    tries = waits.await_count
    await pass_time(cloud, minutes=30)

    assert waits.await_count == tries


async def test_command_without_a_connection_fails(cloud: Cloud) -> None:
    """A command that can't be sent shows an error, and isn't sent later."""
    await cloud.set_up()
    await drop(cloud)

    with pytest.raises(HomeAssistantError) as err:
        await command(cloud, "vacuum", "start", VACUUM)
    assert err.value.translation_key == "cloud_disconnected"

    cloud.answer()
    await pass_time(cloud, minutes=5)
    assert state(cloud, AWS_BROKER) == "on"
    assert all(robot.commands == [] for robot in cloud.connections)


async def test_command_to_an_unavailable_robot(cloud: Cloud) -> None:
    """Home Assistant skips it without an error, as the README says."""
    await cloud.set_up()
    await drop(cloud)
    await pass_time(cloud, minutes=6)
    assert state(cloud, VACUUM) == STATE_UNAVAILABLE

    await command(cloud, "vacuum", "start", VACUUM)

    assert all(robot.commands == [] for robot in cloud.connections)


@pytest.mark.parametrize("step", ["_login", "_load_robot_details"])
async def test_slow_first_login(cloud: Cloud, waits: AsyncMock, step: str) -> None:
    """No retry starts beside it, as that would open a second connection."""
    asked, answer = asyncio.Event(), asyncio.Event()
    original = getattr(RestAPI, step)

    async def slow(api: RestAPI) -> None:
        asked.set()
        await answer.wait()
        await original(api)

    with patch.object(RestAPI, step, slow):
        set_up = cloud.hass.async_create_background_task(
            cloud.hass.config_entries.async_setup(cloud.entry.entry_id), "set up"
        )
        await asked.wait()
        await pass_polls(cloud, 10)
        assert waits.await_count == 0
        answer.set()
        await set_up

    await pass_time(cloud, minutes=5)
    assert len(cloud.connections) == 1
    assert state(cloud, VACUUM) == "docked"


def refused() -> tuple[Future, int]:
    """Return what the library does for a message that it refuses."""
    future: Future = Future()
    future.set_exception(RuntimeError("closed"))
    return future, 0


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"side_effect": RuntimeError("closed")}, id="raises"),
        pytest.param({"return_value": refused()}, id="refuses"),
    ],
)
async def test_command_that_fails_to_send(
    cloud: Cloud, answer: dict[str, object]
) -> None:
    """The library refusing a command shows the same error."""
    await cloud.set_up()

    with (
        patch.object(cloud.robot, "publish", **answer),
        pytest.raises(HomeAssistantError) as err,
    ):
        await command(cloud, "vacuum", "start", VACUUM)

    assert err.value.translation_key == "cloud_disconnected"


async def test_led_that_fails_to_change(cloud: Cloud) -> None:
    """The LED doesn't show a change that wasn't sent."""
    cloud.shadow["led"] = {"ledEnable": False, "ledIntensity": 80, "ledMode": "1"}
    await cloud.set_up()
    data = cloud.robot.client.data

    with (
        patch.object(cloud.robot, "publish", return_value=refused()),
        pytest.raises(HomeAssistantError),
    ):
        await command(cloud, "light", "turn_on", LED)
    assert data["led"]["ledEnable"] is False

    await command(cloud, "light", "turn_on", LED)
    sent = {"ledEnable": True, "ledIntensity": 80, "ledMode": "1"}
    assert cloud.robot.commands == [{"led": sent}]
    assert data["led"] == sent


async def test_entities_without_a_connection(cloud: Cloud) -> None:
    """The last state stays for a short drop, but not for a long one."""
    await cloud.set_up()
    await drop(cloud)

    await pass_time(cloud, minutes=4)
    assert state(cloud, VACUUM) == "docked"
    assert state(cloud, AWS_BROKER) == "off"

    await pass_time(cloud, minutes=2)
    assert state(cloud, VACUUM) == STATE_UNAVAILABLE
    assert state(cloud, POWER_SUPPLY) == STATE_UNAVAILABLE
    assert state(cloud, AWS_BROKER) == "off"

    cloud.answer()
    await pass_time(cloud, minutes=5)
    assert state(cloud, VACUUM) == "docked"
    assert state(cloud, POWER_SUPPLY) == "on"
    assert state(cloud, AWS_BROKER) == "on"


async def test_connection_that_resumes_by_itself(cloud: Cloud) -> None:
    """A connection that the library restores counts as connected again."""
    await cloud.set_up()
    robot = cloud.robot
    robot.client._on_connection_closed(robot, mqtt.OnConnectionClosedData())
    await pass_time(cloud, minutes=1)
    robot.client._on_connection_resumed(
        robot, mqtt.ConnectReturnCode.ACCEPTED, session_present=True
    )
    await pass_time(cloud, minutes=10)

    assert len(cloud.connections) == 1
    assert state(cloud, VACUUM) == "docked"
