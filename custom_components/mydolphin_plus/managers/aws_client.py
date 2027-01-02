from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from typing import Any

import aiofiles
from awscrt import auth, mqtt
from awsiot import mqtt_connection_builder
from homeassistant.const import CONF_MODE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import dispatcher_send
from homeassistant.helpers.event import async_call_later

from ..common.clean_modes import CleanModes
from ..common.connection_callbacks import ConnectionCallbacks
from ..common.connectivity_status import IGNORED_TRANSITIONS, ConnectivityStatus
from ..common.consts import (
    API_RESPONSE_DATA_ACCESS_KEY_ID,
    API_RESPONSE_DATA_SECRET_ACCESS_KEY,
    API_RESPONSE_DATA_TOKEN,
    ATTR_REMOTE_CONTROL_MODE_EXIT,
    AWS_IOT_PORT,
    AWS_IOT_URL,
    AWS_REGION,
    CA_FILE_NAME,
    CYCLE_TIME_AFTER_START_TIMEOUT_SECONDS,
    DATA_CYCLE_INFO_CLEANING_MODE_DURATION,
    DATA_FILTER_BAG_INDICATION_RESET_FBI_COMMAND,
    DATA_LED_ENABLE,
    DATA_LED_INTENSITY,
    DATA_LED_MODE,
    DATA_ROBOT_FAMILY,
    DATA_ROOT_STATE,
    DATA_ROOT_TIMESTAMP,
    DATA_ROOT_VERSION,
    DATA_SCHEDULE_CLEANING_MODE,
    DATA_SCHEDULE_IS_ENABLED,
    DATA_SCHEDULE_TIME,
    DATA_SCHEDULE_TIME_HOURS,
    DATA_SCHEDULE_TIME_MINUTES,
    DATA_SECTION_ACTIVITY,
    DATA_SECTION_CLEANING_MODES,
    DATA_SECTION_CYCLE_INFO,
    DATA_SECTION_DYNAMIC,
    DATA_SECTION_FILTER_BAG_INDICATION,
    DATA_SECTION_LED,
    DATA_SECTION_SYSTEM_STATE,
    DATA_SECTION_WIFI,
    DATA_STATE_DESIRED,
    DATA_STATE_REPORTED,
    DATA_SYSTEM_STATE_PWS_STATE,
    DATA_SYSTEM_STATE_ROBOT_STATE,
    DATA_WIFI_NETWORK_NAME,
    DEFAULT_ENABLE,
    DEFAULT_LED_INTENSITY,
    DEFAULT_TIME_PART,
    DOMAIN,
    DYNAMIC_CONTENT,
    DYNAMIC_CONTENT_DIRECTION,
    DYNAMIC_CONTENT_MOTOR_UNIT_SERIAL,
    DYNAMIC_CONTENT_REMOTE_CONTROL_MODE,
    DYNAMIC_CONTENT_SERIAL_NUMBER,
    DYNAMIC_CONTENT_SPEED,
    DYNAMIC_DESCRIPTION,
    DYNAMIC_DESCRIPTION_JOYSTICK,
    DYNAMIC_DESCRIPTION_TEMPERATURE,
    DYNAMIC_TYPE,
    DYNAMIC_TYPE_PWS_REQUEST,
    LED_MODE_BLINKING,
    MANUAL_MODE_TIMEOUT_SECONDS,
    MQTT_MESSAGE_ENCODING,
    SIGNAL_AWS_CLIENT_STATUS,
    TOPIC_CALLBACK_ACCEPTED,
    TOPIC_CALLBACK_REJECTED,
    WS_DATA_DIFF,
    WS_DATA_TIMESTAMP,
    WS_DATA_VERSION,
    WS_LAST_UPDATE,
)
from ..common.joystick_direction import JoystickDirection
from ..common.power_supply_state import RUNNING_STATES, PowerSupplyState
from ..common.redaction import redact
from ..common.robot_family import RobotFamily
from ..common.robot_state import RobotState
from ..models.exceptions import CommandNotSentError
from ..models.topic_data import TopicData
from .config_manager import ConfigManager

_LOGGER = logging.getLogger(__name__)


class AWSClient:
    _awsiot_client: mqtt.Connection | None
    _robot_family: RobotFamily | None

    _topic_data: TopicData | None
    _status: ConnectivityStatus | None

    def __init__(
        self,
        hass: HomeAssistant | None,
        config_manager: ConfigManager,
        on_data_update_callback: Callable[[], None],
    ) -> None:
        try:
            awsiot_id = (
                DOMAIN if config_manager.entry_id is None else config_manager.entry_id
            )

            self._hass = hass
            self._loop = asyncio.new_event_loop() if hass is None else hass.loop
            self._config_manager = config_manager
            self._awsiot_id = awsiot_id
            self._robot_family = None

            self._api_data: dict[str, Any] = {}
            self._data: dict[str, Any] = {}

            self._topic_data = None
            self._awsiot_client = None
            self._messages_published: dict[int, dict[str, str]] = {}

            # Clean mode of the last start from Home Assistant, and when it was
            self._started_mode: str | None = None
            self._started_at: float | None = None

            self._cancel_manual_mode_timer: CALLBACK_TYPE | None = None

            self._status = None

            self._is_closed = False

            self._local_async_dispatcher_send: Callable[..., None] | None = None
            self._on_data_update_callback = on_data_update_callback

            self._connection_callbacks: dict[
                ConnectionCallbacks, Callable[..., None]
            ] = {
                ConnectionCallbacks.SUCCESS: self._on_connection_success,
                ConnectionCallbacks.FAILURE: self._on_connection_failure,
                ConnectionCallbacks.CLOSED: self._on_connection_closed,
                ConnectionCallbacks.INTERRUPTED: self._on_connection_interrupted,
                ConnectionCallbacks.RESUMED: self._on_connection_resumed,
            }

            self._dynamic_message_handlers: dict[
                str | None, Callable[[dict[str, Any]], None]
            ] = {DYNAMIC_TYPE_PWS_REQUEST: self._on_pws_request_message}

            self._on_publish_completed_callback = lambda f: self._on_publish_completed(
                f
            )

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            _LOGGER.error(
                f"Failed to load MyDolphin Plus WS, error: {ex}, line: {line_number}"
            )

    @property
    def status(self) -> str | None:
        status = self._status

        return status

    @property
    def _topics(self) -> TopicData:
        """The topics, which are known once it starts to connect."""
        if self._topic_data is None:
            raise RuntimeError("The AWS client has not been initialized")

        return self._topic_data

    @property
    def _connection(self) -> mqtt.Connection:
        if self._awsiot_client is None:
            raise RuntimeError("The AWS connection is closed")

        return self._awsiot_client

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    @property
    def network_name(self) -> str | None:
        """The Wi-Fi network the power supply is on, once it has reported it."""
        wifi = self.data.get(DATA_SECTION_WIFI)
        network_name = (
            wifi.get(DATA_WIFI_NETWORK_NAME) if isinstance(wifi, dict) else None
        )

        # Logging an unexpected message needs this, so it must not fail on one
        return network_name if isinstance(network_name, str) else None

    def _redact(self, value: Any) -> str:
        """Return a value as text for the log, without what identifies the user."""
        return redact(
            value,
            (
                self._config_manager.motor_unit_serial,
                self._config_manager.serial_number,
            ),
            self.network_name,
        )

    async def close(self) -> None:
        """Disconnect for good, even if a connection is still being made."""
        self._is_closed = True
        self._stop_manual_mode_timer()

        await self.terminate()

    async def terminate(self) -> None:
        try:

            def _on_terminate_future_completed(future: Future[dict[str, Any]]) -> None:
                future.result()

                self._awsiot_client = None

            if self._awsiot_client is not None:
                disconnect_future = self._awsiot_client.disconnect()
                disconnect_future.add_done_callback(_on_terminate_future_completed)

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            _LOGGER.warning(
                "Failed to gracefully shutdown AWS IOT Client, setting it to None, "
                f"Error: {ex}, Line: {line_number}"
            )

            self._awsiot_client = None

        self._set_status(ConnectivityStatus.DISCONNECTED, "terminate requested")

    async def initialize(self) -> None:
        try:
            self._set_status(
                ConnectivityStatus.CONNECTING, "Initializing MyDolphin AWS IOT WS"
            )

            aws_token = self._api_data.get(API_RESPONSE_DATA_TOKEN)
            aws_key = self._api_data.get(API_RESPONSE_DATA_ACCESS_KEY_ID)
            aws_secret = self._api_data.get(API_RESPONSE_DATA_SECRET_ACCESS_KEY)

            _LOGGER.debug("AWS IAM Credentials loaded")

            self._topic_data = TopicData(self._config_manager.motor_unit_serial)

            ca_content = await self._get_certificate()

            if self._hass is not None:
                client = await self._hass.async_add_executor_job(
                    self._get_client, aws_key, aws_secret, aws_token, ca_content
                )

            else:
                client = self._get_client(aws_key, aws_secret, aws_token, ca_content)

            # Closed while the certificate and client were loading
            if self._is_closed:
                return

            def _on_connect_future_completed(future: Future[dict[str, Any]]) -> None:
                future_results = future.result()
                _LOGGER.info(f"_on_connect_future_completed: {future_results}")

                self._awsiot_client = client

            connect_future = client.connect()
            connect_future.add_done_callback(_on_connect_future_completed)

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            message = f"Failed to initialize MyDolphin Plus WS, error: {ex}, line: {line_number}"

            self._set_status(ConnectivityStatus.FAILED, message)

    def _get_client(
        self,
        aws_key: str | None,
        aws_secret: str | None,
        aws_token: str | None,
        ca_content: bytes,
    ) -> mqtt.Connection:
        credentials_provider = auth.AwsCredentialsProvider.new_static(
            aws_key, aws_secret, aws_token
        )

        client = mqtt_connection_builder.websockets_with_default_aws_signing(
            endpoint=AWS_IOT_URL,
            port=AWS_IOT_PORT,
            region=AWS_REGION,
            ca_bytes=ca_content,
            credentials_provider=credentials_provider,
            client_id=self._awsiot_id,
            clean_session=False,
            keep_alive_secs=30,
            on_connection_success=self._connection_callbacks.get(
                ConnectionCallbacks.SUCCESS
            ),
            on_connection_failure=self._connection_callbacks.get(
                ConnectionCallbacks.FAILURE
            ),
            on_connection_closed=self._connection_callbacks.get(
                ConnectionCallbacks.CLOSED
            ),
            on_connection_interrupted=self._connection_callbacks.get(
                ConnectionCallbacks.INTERRUPTED
            ),
            on_connection_resumed=self._connection_callbacks.get(
                ConnectionCallbacks.RESUMED
            ),
        )

        return client

    def _subscribe(self) -> None:
        _LOGGER.debug(f"Subscribing topics: {self._redact(self._topics.subscribe)}")

        topics_to_subscribe = self._topics.subscribe.copy()

        def _on_subscribe_future_completed(future: Future[dict[str, Any]]) -> None:
            subscribe_result = future.result()
            _LOGGER.info(
                f"Subscribed `{self._redact(subscribe_result)}` "
                f"with {subscribe_result['qos']}"
            )

            if len(topics_to_subscribe) > 0:
                next_topic = topics_to_subscribe[0]
                topics_to_subscribe.remove(next_topic)

                next_subscribe_future, next_packet_id = self._connection.subscribe(
                    topic=next_topic,
                    qos=mqtt.QoS.AT_MOST_ONCE,
                    callback=self._message_callback,
                )
                next_subscribe_future.add_done_callback(_on_subscribe_future_completed)

        first_topic = topics_to_subscribe[0]

        topics_to_subscribe.remove(first_topic)

        subscribe_future, packet_id = self._connection.subscribe(
            topic=first_topic,
            qos=mqtt.QoS.AT_MOST_ONCE,
            callback=self._message_callback,
        )
        subscribe_future.add_done_callback(_on_subscribe_future_completed)

    async def update_api_data(self, api_data: dict[str, Any]) -> None:
        self._api_data = api_data

        if api_data is None:
            self._robot_family = RobotFamily.ALL

        else:
            robot_family_str = api_data.get(DATA_ROBOT_FAMILY)
            self._robot_family = RobotFamily.from_string(robot_family_str)

    async def update(self) -> None:
        try:
            if self._status == ConnectivityStatus.CONNECTED:
                _LOGGER.debug("Connected. Refresh details")

                now = datetime.now().timestamp()

                self.data[WS_LAST_UPDATE] = int(now)

                self._publish(self._topics.get)

        except CommandNotSentError as ex:
            _LOGGER.warning(str(ex))

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            _LOGGER.error(f"Failed to update WS data, error: {ex}, line: {line_number}")

    def _on_connection_success(
        self, connection: mqtt.Connection, callback_data: Any
    ) -> None:
        if isinstance(callback_data, mqtt.OnConnectionSuccessData):
            # Closed while connecting, when there was no connection to close yet
            if self._is_closed:
                connection.disconnect()
                return

            _LOGGER.debug(f"AWS IoT successfully connected, URL: {AWS_IOT_URL}")
            self._awsiot_client = connection

            self._subscribe()

            self._set_status(ConnectivityStatus.CONNECTED)

    def _on_connection_failure(
        self, connection: mqtt.Connection | None, callback_data: Any
    ) -> None:
        if connection is not None and isinstance(
            callback_data, mqtt.OnConnectionFailureData
        ):
            message = f"AWS IoT connection failed, Error: {callback_data.error}"

            self._set_status(ConnectivityStatus.FAILED, message)

    def _on_connection_closed(
        self, connection: mqtt.Connection | None, callback_data: Any
    ) -> None:
        if connection is not None and isinstance(
            callback_data, mqtt.OnConnectionClosedData
        ):
            message = "AWS IoT connection was closed"

            self._set_status(ConnectivityStatus.DISCONNECTED, message)

    def _on_connection_interrupted(
        self, connection: mqtt.Connection | None, error: Any, **_kwargs: Any
    ) -> None:
        message = f"AWS IoT connection interrupted, Error: {error}"

        if connection is None:
            _LOGGER.error(message)

        else:
            self._set_status(ConnectivityStatus.FAILED, message)

    def _on_connection_resumed(
        self,
        connection: mqtt.Connection,
        return_code: mqtt.ConnectReturnCode,
        session_present: bool,
        **_kwargs: Any,
    ) -> None:
        _LOGGER.debug(
            f"AWS IoT connection resumed, Code: {return_code}, Session Present: {session_present}"
        )
        self._awsiot_client = connection

        if return_code == mqtt.ConnectReturnCode.ACCEPTED and not session_present:
            _LOGGER.debug("Resubscribing to existing topics")

            resubscribe_future, _ = connection.resubscribe_existing_topics()

            resubscribe_future.add_done_callback(self._on_resubscribe_complete)

        self._set_status(ConnectivityStatus.CONNECTED)

    def _on_resubscribe_complete(
        self, resubscribe_future: Future[dict[str, Any]]
    ) -> None:
        resubscribe_results = resubscribe_future.result()
        _LOGGER.info(f"Resubscribe results: {self._redact(resubscribe_results)}")

        for topic, qos in resubscribe_results["topics"]:
            if qos is None:
                _LOGGER.error(
                    f"Server rejected resubscribe to topic: {self._redact(topic)}"
                )

    def _message_callback(
        self,
        topic: str,
        payload: bytes,
        dup: bool,
        qos: mqtt.QoS,
        retain: bool,
        **kwargs: Any,
    ) -> None:
        payload_data: dict[str, Any] | None = None

        try:
            message_payload = payload.decode(MQTT_MESSAGE_ENCODING)
            has_message = len(message_payload) <= 0
            data: dict[str, Any] = {} if has_message else json.loads(message_payload)
            payload_data = data

            _LOGGER.debug(f"Message received, Topic: {self._redact(topic)}")

            if topic.endswith(TOPIC_CALLBACK_REJECTED):
                _LOGGER.warning(
                    f"Rejected message for {self._redact(topic)}, "
                    f"Message: {self._redact(data)}"
                )

            elif topic == self._topics.dynamic:
                self._on_dynamic_content_received(data)

            elif topic.endswith(TOPIC_CALLBACK_ACCEPTED):
                _LOGGER.debug(f"Payload: {self._redact(data)}")

                version = data.get(DATA_ROOT_VERSION)
                server_timestamp: int = data[DATA_ROOT_TIMESTAMP]

                now = datetime.now().timestamp()
                diff = int(now) - server_timestamp

                self.data[WS_DATA_VERSION] = version
                self.data[WS_DATA_TIMESTAMP] = server_timestamp
                self.data[WS_DATA_DIFF] = diff

                state = data.get(DATA_ROOT_STATE, {})
                reported = state.get(DATA_STATE_REPORTED, {})

                for category in reported.keys():
                    category_data = reported.get(category)

                    if category_data is not None:
                        latest_data = self.data.get(category)

                        if isinstance(latest_data, dict):
                            self.data[category].update(category_data)

                        else:
                            self.data[category] = category_data

                self._leave_manual_mode_when_stopped()

                # Trigger callback for real-time updates
                self._on_data_update_callback()

                if topic == self._topics.get_accepted:
                    if self._robot_family == RobotFamily.M700:
                        self._read_temperature_and_in_water_details()

                elif topic == self._topics.update_accepted:
                    self._send_started_mode_cycle_time(reported)

        except CommandNotSentError as ex:
            # The message itself was read. Only the answer to it wasn't sent
            _LOGGER.warning(str(ex))

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None
            # Nothing can be hidden in a message that couldn't be read
            details = (
                f"{len(payload)} unreadable bytes"
                if payload_data is None
                else self._redact(payload_data)
            )
            message_details = f"Topic: {self._redact(topic)}, Data: {details}"
            error_details = f"Error: {ex!s}, Line: {line_number}"

            _LOGGER.error(
                f"Callback parsing failed, {message_details}, {error_details}"
            )

    def _on_dynamic_content_received(self, message: dict[str, Any]) -> None:
        _LOGGER.debug(f"Dynamic payload: {self._redact(message)}")

        message_type = message.get(DYNAMIC_TYPE)
        content = message.get(DYNAMIC_CONTENT)
        handler = self._dynamic_message_handlers.get(message_type)

        if DATA_SECTION_DYNAMIC not in self.data:
            self.data[DATA_SECTION_DYNAMIC] = {}

        self.data[DATA_SECTION_DYNAMIC][message_type] = content

        if handler is not None:
            handler(message)

        # Trigger callback for real-time updates
        self._on_data_update_callback()

    def _on_pws_request_message(self, message: dict[str, Any]) -> None:
        # Commands, including our own coming back on this topic, nest these in the
        # content
        details = {**message, **(message.get(DYNAMIC_CONTENT) or {})}
        direction = details.get(DYNAMIC_CONTENT_DIRECTION)
        remote_control_mode = details.get(DYNAMIC_CONTENT_REMOTE_CONTROL_MODE)

        if direction is not None:
            self._set_manual_activity(direction)

        if remote_control_mode == ATTR_REMOTE_CONTROL_MODE_EXIT:
            self._set_manual_activity(None)

    def _set_manual_activity(self, direction: str | None) -> None:
        # Messages arrive on another thread. Changing the activity and its timer
        # together on the event loop stops an old timer ending a new command
        self._loop.call_soon_threadsafe(self._async_set_manual_activity, direction)

    @callback
    def _async_set_manual_activity(self, direction: str | None) -> None:
        self._stop_manual_mode_timer()
        self.data[DATA_SECTION_ACTIVITY] = direction

        if direction is not None and not self._is_closed and self._hass is not None:
            self._cancel_manual_mode_timer = async_call_later(
                self._hass, MANUAL_MODE_TIMEOUT_SECONDS, self._async_end_manual_mode
            )

    @callback
    def _async_end_manual_mode(self, _now: datetime) -> None:
        """Leave manual mode when the robot does, as it doesn't report it."""
        self._cancel_manual_mode_timer = None
        self.data[DATA_SECTION_ACTIVITY] = None
        self._on_data_update_callback()

    @callback
    def _stop_manual_mode_timer(self) -> None:
        if self._cancel_manual_mode_timer is not None:
            self._cancel_manual_mode_timer()
            self._cancel_manual_mode_timer = None

    def _leave_manual_mode_when_stopped(self) -> None:
        """Forget manual mode once the robot stops, as nothing reports leaving it."""
        system_state = self.data.get(DATA_SECTION_SYSTEM_STATE, {})
        pws_state = system_state.get(DATA_SYSTEM_STATE_PWS_STATE)

        if pws_state is not None and pws_state not in RUNNING_STATES:
            self._set_manual_activity(None)

    def _send_desired_command(self, payload: dict[str, Any]) -> None:
        data = {DATA_ROOT_STATE: {DATA_STATE_DESIRED: payload}}

        self._publish(self._topics.update, data)

    def _send_dynamic_command(self, description: str, payload: dict[str, Any]) -> None:
        payload[DYNAMIC_TYPE] = DYNAMIC_TYPE_PWS_REQUEST
        payload[DYNAMIC_DESCRIPTION] = description

        self._publish(self._topics.dynamic, payload)

    def _publish(self, topic: str, data: dict[str, Any] | None = None) -> None:
        if data is None:
            data = {}

        payload = json.dumps(data)
        message = f"message {self._redact(data)} to {self._redact(topic)}"

        if self._status != ConnectivityStatus.CONNECTED or self._awsiot_client is None:
            raise CommandNotSentError(
                f"Could not send {message}: not connected to AWS IoT"
            )

        try:
            publish_future, packet_id = self._awsiot_client.publish(
                topic, payload, mqtt.QoS.AT_MOST_ONCE
            )
            # The library reports a message it refuses here, and doesn't raise
            if publish_future.done():
                publish_future.result()
        except Exception as ex:
            raise CommandNotSentError(
                f"Could not send {message}: {self._redact(ex)}"
            ) from ex

        self._pre_publish_message(packet_id, topic, payload)
        publish_future.add_done_callback(self._on_publish_completed_callback)

    def _pre_publish_message(self, message_id: int, topic: str, payload: str) -> None:
        _LOGGER.debug(
            f"Published message to {self._redact(topic)}, Data: {self._redact(payload)}"
        )

        self._messages_published[message_id] = {"topic": topic, "payload": payload}

    def _post_message_published(self, message_id: int) -> None:
        published_data = self._messages_published.get(message_id, {})

        topic = published_data.get("topic")
        payload = published_data.get("payload")

        _LOGGER.info(
            f"Published message #{message_id} to {self._redact(topic)}, "
            f"Data: {self._redact(payload)}"
        )

        del self._messages_published[message_id]

    def _on_publish_completed(
        self, publish_future: Future[dict[str, Any] | None]
    ) -> None:
        publish_results = publish_future.result()
        _LOGGER.debug(f"Publish results: {publish_results}")

        if publish_results is not None and "packet_id" in publish_results:
            packet_id = publish_results["packet_id"]

            self._post_message_published(packet_id)

    def set_cleaning_mode(self, clean_mode: str) -> None:
        data = {DATA_SCHEDULE_CLEANING_MODE: {CONF_MODE: str(clean_mode)}}

        _LOGGER.info(f"Set cleaning mode, Desired: {data}")
        self._send_desired_command(data)

        self._started_mode = clean_mode
        self._started_at = time.monotonic()

    @property
    def was_just_started(self) -> bool:
        """Return whether Home Assistant started a clean in the last minute."""
        return (
            self._started_at is not None
            and time.monotonic() - self._started_at
            <= CYCLE_TIME_AFTER_START_TIMEOUT_SECONDS
        )

    def _send_started_mode_cycle_time(self, reported: dict[str, Any]) -> None:
        """
        Send the robot's own cycle time for the mode Home Assistant started.

        Otherwise the robot keeps the cycle time of its last clean. It ignores
        a cycle time until it starts up, so wait for that, as the app does.
        """
        robot_state = reported.get(DATA_SECTION_SYSTEM_STATE, {}).get(
            DATA_SYSTEM_STATE_ROBOT_STATE
        )

        if self._started_mode is None or robot_state != RobotState.INIT:
            return

        clean_mode = self._started_mode
        self._started_mode = None

        if not self.was_just_started:
            return

        cycle_time = self.data.get(DATA_SECTION_CLEANING_MODES, {}).get(clean_mode)

        if isinstance(cycle_time, int) and cycle_time > 0:
            self.set_cycle_time(cycle_time)

    def set_cycle_time(self, cycle_time: int) -> None:
        # A time set here wins over the mode's own time from a recent start
        self._started_mode = None

        data = {
            DATA_SECTION_CYCLE_INFO: {
                DATA_CYCLE_INFO_CLEANING_MODE_DURATION: cycle_time,
            }
        }

        _LOGGER.info(f"Set cycle time, Desired: {data}")
        self._send_desired_command(data)

    def set_led_mode(self, mode: int) -> None:
        data = self._get_led_settings(DATA_LED_MODE, mode)

        _LOGGER.info(f"Set led mode, Desired: {data}")
        self._send_led_settings(data)

    def set_led_intensity(self, intensity: float) -> None:
        data = self._get_led_settings(DATA_LED_INTENSITY, intensity)

        _LOGGER.info(f"Set led intensity, Desired: {data}")
        self._send_led_settings(data)

    def set_led_enabled(self, is_enabled: bool) -> None:
        data = self._get_led_settings(DATA_LED_ENABLE, is_enabled)

        _LOGGER.info(f"Set led enabled mode, Desired: {data}")
        self._send_led_settings(data)

    def set_joystick_mode(self, direction: JoystickDirection) -> None:
        request_data = {
            DYNAMIC_CONTENT: {
                DYNAMIC_CONTENT_SPEED: direction.get_speed(),
                DYNAMIC_CONTENT_DIRECTION: direction,
            }
        }

        self._send_dynamic_command(DYNAMIC_DESCRIPTION_JOYSTICK, request_data)

    def exit_joystick_mode(self) -> None:
        request_data = {
            DYNAMIC_CONTENT: {
                DYNAMIC_CONTENT_REMOTE_CONTROL_MODE: ATTR_REMOTE_CONTROL_MODE_EXIT
            }
        }

        self._send_dynamic_command(DYNAMIC_DESCRIPTION_JOYSTICK, request_data)

    def _read_temperature_and_in_water_details(self) -> None:
        motor_unit_serial = self._config_manager.motor_unit_serial
        serial_number = self._config_manager.serial_number

        request_data = {
            DYNAMIC_CONTENT_SERIAL_NUMBER: serial_number,
            DYNAMIC_CONTENT_MOTOR_UNIT_SERIAL: motor_unit_serial,
        }

        self._send_dynamic_command(DYNAMIC_DESCRIPTION_TEMPERATURE, request_data)

    def pickup(self) -> None:
        self.set_cleaning_mode(CleanModes.PICKUP)

    def pause(self) -> None:
        # A start that hasn't begun is over too, so it has no cycle time to send
        self._started_mode = None

        request_data = {
            DATA_SECTION_SYSTEM_STATE: {
                DATA_SYSTEM_STATE_PWS_STATE: PowerSupplyState.OFF.value
            }
        }

        _LOGGER.info(f"Set power state, Desired: {request_data}")
        self._send_desired_command(request_data)

    def reset_filter_indicator(self) -> None:
        request_data = {
            DATA_SECTION_FILTER_BAG_INDICATION: {
                DATA_FILTER_BAG_INDICATION_RESET_FBI_COMMAND: True
            }
        }

        _LOGGER.info(f"Reset filter bag indicator, Desired: {request_data}")
        self._send_desired_command(request_data)

    @staticmethod
    def _get_schedule_settings(
        enabled: bool, mode: str, job_time: str | None
    ) -> dict[str, Any]:
        hours = DEFAULT_TIME_PART
        minutes = DEFAULT_TIME_PART

        if enabled and job_time is not None:
            job_time_parts = job_time.split(":")
            hours = int(job_time_parts[0])
            minutes = int(job_time_parts[1])

        data = {
            DATA_SCHEDULE_IS_ENABLED: enabled,
            DATA_SCHEDULE_CLEANING_MODE: {CONF_MODE: mode},
            DATA_SCHEDULE_TIME: {
                DATA_SCHEDULE_TIME_HOURS: hours,
                DATA_SCHEDULE_TIME_MINUTES: minutes,
            },
        }

        return data

    def _get_led_settings(self, key: str, value: float) -> dict[str, Any]:
        default_data = {
            DATA_LED_ENABLE: DEFAULT_ENABLE,
            DATA_LED_INTENSITY: DEFAULT_LED_INTENSITY,
            DATA_LED_MODE: LED_MODE_BLINKING,
        }

        return {
            DATA_SECTION_LED: {
                **self.data.get(DATA_SECTION_LED, default_data),
                key: value,
            }
        }

    def _send_led_settings(self, data: dict[str, Any]) -> None:
        """Send the LED's settings, and show them before the robot confirms."""
        self._send_desired_command(data)

        self.data.setdefault(DATA_SECTION_LED, {}).update(data[DATA_SECTION_LED])

    def _set_status(
        self, status: ConnectivityStatus, message: str | None = None
    ) -> None:
        log_level = ConnectivityStatus.get_log_level(status)

        if status != self._status:
            ignored_transitions = (
                []
                if self._status is None
                else IGNORED_TRANSITIONS.get(self._status, [])
            )
            should_perform_action = status not in ignored_transitions

            log_message = f"Status update {self._status} --> {status}"

            if not should_perform_action:
                log_message = f"{log_message}, no action will be performed"

            if message is not None:
                log_message = f"{log_message}, {message}"

            _LOGGER.log(log_level, log_message)

            if should_perform_action:
                self._status = status

                self._async_dispatcher_send(
                    SIGNAL_AWS_CLIENT_STATUS,
                    self._config_manager.entry_id,
                    status,
                )

        else:
            log_message = f"Status is {status}"

            if message is not None:
                log_message = f"{log_message}, {message}"

            _LOGGER.log(log_level, log_message)

    def set_local_async_dispatcher_send(self, callback: Callable[..., None]) -> None:
        self._local_async_dispatcher_send = callback

    def _async_dispatcher_send(self, signal: str, *args: Any) -> None:
        if self._hass is not None:
            dispatcher_send(self._hass, signal, *args)

        elif self._local_async_dispatcher_send is not None:
            self._local_async_dispatcher_send(signal, *args)

    @staticmethod
    async def _get_certificate() -> bytes:
        script_dir = os.path.dirname(__file__)
        ca_file_path = os.path.join(script_dir, CA_FILE_NAME)

        _LOGGER.debug(f"Loading CA file from {ca_file_path}")

        ca_file = await aiofiles.open(ca_file_path, mode="rb")
        ca_content: bytes = await ca_file.read()
        await ca_file.close()

        return ca_content
