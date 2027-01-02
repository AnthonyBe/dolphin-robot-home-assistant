"""A stand-in for the Maytronics cloud, for tests that set the integration up."""

from __future__ import annotations

import copy
import json
import time
from collections import deque
from concurrent.futures import Future
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from awscrt import mqtt
from homeassistant.config_entries import STORAGE_VERSION
from homeassistant.const import CONF_USERNAME
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.mydolphin_plus.common.consts import (
    AUTHENTICATE_USER_URL,
    AWS_STS_TOKEN_URL,
    CONFIGURATION_FILE,
    DOMAIN,
    ROBOT_DETAILS_URL,
    ROBOT_FEATURES_URL,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.test_util.aiohttp import (
        AiohttpClientMocker,
    )

    from custom_components.mydolphin_plus.managers.aws_client import AWSClient

SERIAL = "SERIAL1"
MOTOR = "MOTOR1"
SHADOW_TOPIC = f"$aws/things/{MOTOR}/shadow"
DYNAMIC_TOPIC = f"Maytronics/{MOTOR}/main"

# The power supply's details, shortened. Nothing says what each value is
PWS_RESPONSE = {
    "type": "pwsResponse",
    "content": ["M4811ABC", 700, "6.05", "iot", "HomeNetwork", "manualMobile"],
}

# What a docked AW6 reports, with the identifying values replaced
SHADOW = {
    "isConnected": {"connected": True},
    "systemState": {
        "pwsState": "holdWeekly",
        "robotState": "notConnected",
        "robotType": "Q7",
        "isBusy": False,
        "rTurnOnCount": 43,
        "timeZone": 660,
    },
    "debug": {"WIFI_RSSI": -42},
    "wifi": {"netName": "Pool"},
    "filterBagIndication": {"state": 0, "resetFBI": False},
    "cycleInfo": {
        "cleaningMode": {"mode": "ultra", "cycleTime": 120},
        "cycleStartTimeUTC": 1797616768,
    },
    "robotError": {"errorCode": 7, "turnOnCount": 26},
    "pwsError": {"errorCode": 255, "turnOnCount": 65535},
    "cleaningModes": {"all": 120, "short": 60, "ultra": 120, "pickup": 5},
    "led": {"ledEnable": True, "ledIntensity": 80, "ledMode": 1},
    "versions": {
        "pwsVersion": {"pwsHwVersion": "00", "pwsSwVersion": "10.2011"},
        "robotVersion": {"muHwVersion": "09", "muSwVersion": "6.05"},
    },
}

CLEANING = {"systemState": {"pwsState": "on", "robotState": "scanning"}}
DOCKED = {"systemState": {"pwsState": "holdWeekly", "robotState": "notConnected"}}


def _done(result: Any = None) -> Future:
    future: Future = Future()
    future.set_result(result)
    return future


class FakeConnection:
    """An AWS IoT connection that answers at once and records what is sent."""

    def __init__(self, client: AWSClient, shadow: dict) -> None:
        """Connect the client to a robot with the given shadow."""
        self.client = client
        self.shadow = shadow
        self.commands: list[dict] = []
        self.disconnected = False

    def connect(self) -> Future:
        """Report success, as AWS does before the future completes."""
        self.client._on_connection_success(self, mqtt.OnConnectionSuccessData())
        return _done({"session_present": False})

    def disconnect(self) -> Future:
        """Record the disconnection."""
        self.disconnected = True
        return _done()

    def subscribe(self, topic: str, **kwargs: Any) -> tuple[Future, int]:
        """Accept any subscription."""
        return _done({"topic": topic, "qos": kwargs["qos"]}), 1

    def publish(self, topic: str, payload: str, _qos: object) -> tuple[Future, int]:
        """Answer a request for the shadow, and record anything else."""
        data = json.loads(payload)

        if topic == f"{SHADOW_TOPIC}/get":
            self.report(self.shadow, topic="get")
        elif topic == DYNAMIC_TOPIC:
            self.commands.append(data)
            # The integration subscribes to this topic, so it gets its own commands
            self.report_dynamic(data)
        else:
            self.commands.append(data["state"]["desired"])

        # Without a packet ID the client doesn't expect an acknowledgement
        return _done(), 1

    def report(self, reported: dict, topic: str = "update") -> None:
        """Send a shadow document to the integration."""
        self._send(
            f"{SHADOW_TOPIC}/{topic}/accepted",
            {
                "state": {"reported": copy.deepcopy(reported)},
                "timestamp": int(time.time()),
                "version": 1,
            },
        )

    def report_dynamic(self, message: dict) -> None:
        """Send a message on the robot's own topic."""
        self._send(DYNAMIC_TOPIC, message)

    def _send(self, topic: str, message: dict) -> None:
        self.client._message_callback(
            topic, json.dumps(message).encode(), dup=False, qos=0, retain=False
        )


class Cloud:
    """The Maytronics account, its robot and the connections made to it."""

    def __init__(
        self,
        hass: HomeAssistant,
        freezer: FrozenDateTimeFactory,
        aioclient_mock: AiohttpClientMocker,
        hass_storage: dict[str, Any],
    ) -> None:
        """Answer the integration's web requests and store its login."""
        self.hass = hass
        self.freezer = freezer
        self.shadow = copy.deepcopy(SHADOW)
        self.connections: deque[FakeConnection] = deque()
        self.web = aioclient_mock
        self.storage = hass_storage
        self.add_entry()
        self.answer()

    def add_entry(self) -> None:
        """Add the robot to Home Assistant, logged in but not set up yet."""
        self.entry = MockConfigEntry(
            domain=DOMAIN,
            title="MyDolphin Plus",
            unique_id=SERIAL,
            data={CONF_USERNAME: "me@example.com"},
        )
        self.entry.add_to_hass(self.hass)

        self.storage[CONFIGURATION_FILE] = {
            "version": STORAGE_VERSION,
            "key": CONFIGURATION_FILE,
            "data": {
                self.entry.entry_id: {
                    "id-token": "id",
                    "refresh-token": "refresh",
                    "id-token-expires-at": time.time() + 10**7,
                    "serial-number": SERIAL,
                    "motor-unit-serial": MOTOR,
                }
            },
        }

    def answer(self, family: str = "M600") -> None:
        """Set up the web replies for a robot of the given family."""
        self.web.clear_requests()

        profile = {"Sernum": SERIAL, "eSERNUM": MOTOR, "MyRobotName": "Willy"}
        details = {"PARTDES": "DOLPHIN AQUAWIZE AW6", "RobotFamily": family}
        modes = [{"id": sub} for sub in ("291", "23", "22", "25", "24")]
        features = {"features": [{"id": "2", "subFeatures": modes}]}
        keys = {"Token": "t", "AccessKeyId": "a", "SecretAccessKey": "s"}

        for method, url, data in (
            ("post", AUTHENTICATE_USER_URL, profile),
            ("post", ROBOT_DETAILS_URL, details),
            ("get", ROBOT_FEATURES_URL, features),
            ("get", AWS_STS_TOKEN_URL, keys),
        ):
            self.web.request(method, url, json={"Status": "1", "Data": data})

    def connect(self, client: AWSClient, *_args: Any) -> FakeConnection:
        """Stand in for AWSClient._get_client."""
        self.connections.append(FakeConnection(client, self.shadow))
        return self.connections[-1]

    @property
    def robot(self) -> FakeConnection:
        """The current connection to the robot."""
        return self.connections[-1]

    async def set_up(self) -> None:
        """Set the integration up and wait for its entities."""
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.settle()

    async def settle(self) -> None:
        """Let the next poll run."""
        await self.hass.async_block_till_done()
        self.freezer.tick(timedelta(seconds=31))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()

    async def wait(self, seconds: int) -> None:
        """Let time pass a second at a time, with every timer that falls due."""
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    async def report(self, **sections: Any) -> None:
        """Change sections of the shadow and let the integration see it."""
        for name, values in sections.items():
            self.shadow[name] = {**self.shadow.get(name, {}), **values}

        self.robot.report(self.shadow)
        await self.settle()
