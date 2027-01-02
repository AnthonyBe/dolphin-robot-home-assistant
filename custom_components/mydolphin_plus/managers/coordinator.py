import logging
import sys
import time
from asyncio import sleep
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.button import ButtonService
from homeassistant.components.number import NumberService
from homeassistant.components.remote import RemoteService, RemoteServiceArgument
from homeassistant.components.vacuum import (
    VacuumActivity,
    VacuumService,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ICON,
    ATTR_MODE,
    ATTR_STATE,
    CONF_STATE,
    SERVICE_SELECT_OPTION,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from ..common.calculated_state import CalculatedState
from ..common.clean_modes import CleanModes
from ..common.connectivity_status import ConnectivityStatus
from ..common.consts import (
    ATTR_ACTIONS,
    ATTR_ATTRIBUTES,
    ATTR_EXPECTED_END_TIME,
    ATTR_IS_ON,
    ATTR_RESET_FBI,
    ATTR_START_TIME,
    ATTR_STATUS,
    AWS_RECONNECT_GRACE,
    CLOCK_HOURS_ICON,
    CLOCK_HOURS_NONE,
    CLOCK_HOURS_TEXT,
    CLOUD_LOST_AFTER,
    CONFIGURATION_URL,
    DATA_CYCLE_INFO_CLEANING_MODE,
    DATA_CYCLE_INFO_CLEANING_MODE_DURATION,
    DATA_CYCLE_INFO_CLEANING_MODE_START_TIME,
    DATA_DEBUG_WIFI_RSSI,
    DATA_ERROR_CODE,
    DATA_ERROR_TURN_ON_COUNT,
    DATA_FILTER_BAG_INDICATION_RESET_FBI,
    DATA_IS_CONNECTED,
    DATA_KEY_AWS_BROKER,
    DATA_KEY_CLEAN_MODE,
    DATA_KEY_CYCLE_COUNT,
    DATA_KEY_CYCLE_TIME,
    DATA_KEY_CYCLE_TIME_LEFT,
    DATA_KEY_FILTER_STATUS,
    DATA_KEY_LED,
    DATA_KEY_LED_INTENSITY,
    DATA_KEY_LED_MODE,
    DATA_KEY_NETWORK_NAME,
    DATA_KEY_POWER_SUPPLY_CONNECTION,
    DATA_KEY_POWER_SUPPLY_STATUS,
    DATA_KEY_PWS_ERROR,
    DATA_KEY_REMOTE,
    DATA_KEY_RESET_FILTER_INDICATOR,
    DATA_KEY_ROBOT_ERROR,
    DATA_KEY_ROBOT_STATUS,
    DATA_KEY_ROBOT_TYPE,
    DATA_KEY_RSSI,
    DATA_KEY_STATUS,
    DATA_KEY_VACUUM,
    DATA_LED_ENABLE,
    DATA_LED_INTENSITY,
    DATA_LED_MODE,
    DATA_ROBOT_CLEAN_MODES,
    DATA_ROBOT_NAME,
    DATA_ROBOT_PRODUCT_DESCRIPTION,
    DATA_ROBOT_PRODUCT_NAME,
    DATA_SECTION_CYCLE_INFO,
    DATA_SECTION_DEBUG,
    DATA_SECTION_DYNAMIC,
    DATA_SECTION_FILTER_BAG_INDICATION,
    DATA_SECTION_IS_CONNECTED,
    DATA_SECTION_LED,
    DATA_SECTION_PWS_ERROR,
    DATA_SECTION_ROBOT_ERROR,
    DATA_SECTION_SYSTEM_STATE,
    DATA_SECTION_VERSIONS,
    DATA_SECTION_WIFI,
    DATA_SYSTEM_STATE_PWS_STATE,
    DATA_SYSTEM_STATE_ROBOT_TYPE,
    DATA_SYSTEM_STATE_TURN_ON_COUNT,
    DATA_VERSIONS_PWS,
    DATA_VERSIONS_PWS_HW,
    DATA_VERSIONS_PWS_SW,
    DATA_VERSIONS_ROBOT,
    DATA_VERSIONS_ROBOT_SW,
    DATA_WIFI_NETWORK_NAME,
    DEFAULT_ENABLE,
    DEFAULT_LED_INTENSITY,
    DEFAULT_NAME,
    DOMAIN,
    DYNAMIC_DESCRIPTION_TEMPERATURE,
    DYNAMIC_TYPE_IOT_RESPONSE,
    ERROR_CLEAN_CODES,
    FILTER_BAG_ICONS,
    FILTER_BAG_STATUS,
    ICON_LED_MODES,
    ISSUE_ROBOT_OFFLINE,
    LED_MODE_BLINKING,
    LED_MODE_ICON_DEFAULT,
    MANUFACTURER,
    PLATFORMS,
    RECONNECT_BACKOFF_MAX,
    REFRESH_COOLDOWN_SECONDS,
    ROBOT_OFFLINE_ALERT_AFTER,
    SIGNAL_API_STATUS,
    SIGNAL_AWS_CLIENT_STATUS,
    UPDATE_API_INTERVAL,
    UPDATE_WS_INTERVAL,
)
from ..common.joystick_direction import JoystickDirection
from ..common.power_supply_state import RUNNING_STATES
from ..common.redaction import redact_data
from ..models.system_details import SystemDetails
from .aws_client import AWSClient
from .config_manager import ConfigManager
from .rest_api import RestAPI

_LOGGER = logging.getLogger(__name__)

# Takes the entity description, then the values to send
type DeviceAction = Callable[..., Awaitable[None]]

type MyDolphinPlusConfigEntry = ConfigEntry[MyDolphinPlusCoordinator]


def offline_issue_id(entry_id: str) -> str:
    """Return the ID of the entry's offline repair."""
    return f"{ISSUE_ROBOT_OFFLINE}_{entry_id}"


@callback
def async_delete_offline_issue(hass: HomeAssistant, entry_id: str) -> None:
    """
    Remove the entry's offline repair, and with it the user's choice to ignore it.

    So don't call this on a reload, only when the repair no longer applies.
    """
    ir.async_delete_issue(hass, DOMAIN, offline_issue_id(entry_id))


class MyDolphinPlusCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """My custom coordinator."""

    config_entry: ConfigEntry

    _api: RestAPI
    _aws_client: AWSClient

    _data_mapping: dict[str, Callable[[EntityDescription], dict[str, Any]]]
    _system_details: SystemDetails

    _last_update_api: float
    _last_update_ws: float

    # When Home Assistant lost, or started waiting for, its connection to the cloud
    _cloud_lost_since: float | None = None

    def __init__(self, hass: HomeAssistant, config_manager: ConfigManager) -> None:
        """Initialize my coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=config_manager.name,
            update_interval=UPDATE_WS_INTERVAL,
            update_method=self._async_update_data,
            # Each command refreshes at once, before the robot has reacted. With
            # Home Assistant's 10 second cooldown, its report then had to wait
            request_refresh_debouncer=Debouncer(
                hass,
                _LOGGER,
                cooldown=REFRESH_COOLDOWN_SECONDS,
                immediate=True,
            ),
        )

        self._api = RestAPI(hass, config_manager)
        self._aws_client = AWSClient(hass, config_manager, self._on_mqtt_data_update)

        self._config_manager = config_manager

        self._data_mapping = {}
        self._system_details = SystemDetails()

        self._last_update_api = 0
        self._last_update_ws = 0
        self._reconnection_attempts = 0
        self._reauth_in_progress = False
        self._reconnect_pending = False
        self._aws_down_since: float | None = None
        self._is_terminated = False
        self.has_platforms = False

        # MQTT debouncing
        self._mqtt_debouncer = Debouncer(
            hass,
            _LOGGER,
            cooldown=1.0,
            immediate=False,
            function=self._debounced_mqtt_refresh,
        )

        # Safety net for maximum MQTT delay
        self._last_mqtt_refresh: float = 0
        self._max_mqtt_delay = 5.0

        self._load_signal_handlers()

    @property
    def robot_name(self) -> str:
        robot_name: str | None = self.api_data.get(DATA_ROBOT_NAME)

        if robot_name is None or robot_name == "":
            robot_name = DEFAULT_NAME

        return robot_name

    @property
    def api_data(self) -> dict[str, Any]:
        data = self._api.data

        return data

    @property
    def clean_modes(self) -> list[str]:
        """Return the clean modes the robot supports and pickup, or every mode."""
        clean_modes = self.api_data.get(DATA_ROBOT_CLEAN_MODES)
        if not clean_modes:
            return list(CleanModes)

        return [*clean_modes, CleanModes.PICKUP]

    @property
    def aws_data(self) -> dict[str, Any]:
        data = self._aws_client.data

        return data

    @property
    def is_power_supply_online(self) -> bool:
        """
        Return whether the power supply is connected to the Maytronics cloud.

        AWS keeps the robot's last state while it is offline and holds
        commands until it comes back, so neither means anything until then.
        Online until the robot's state says otherwise.
        """
        is_connected = self.aws_data.get(DATA_SECTION_IS_CONNECTED, {})

        return is_connected.get(DATA_IS_CONNECTED) is not False

    @property
    def is_cloud_connected(self) -> bool:
        """Return whether Home Assistant is connected, so can send a command."""
        return self._aws_client.status == ConnectivityStatus.CONNECTED

    @property
    def is_state_current(self) -> bool:
        """
        Return whether the robot's state is still worth showing.

        Nothing arrives while Home Assistant isn't connected. The connection drops
        for a moment now and then, and the robot rarely changes in that time, so
        the last state stays for a few minutes.
        """
        return (
            self._cloud_lost_since is None
            or time.monotonic() - self._cloud_lost_since
            < CLOUD_LOST_AFTER.total_seconds()
        )

    @property
    def config_manager(self) -> ConfigManager:
        config_manager = self._config_manager

        return config_manager

    async def on_home_assistant_start(self, _event_data: Event) -> None:
        # The entry can be removed or disabled while Home Assistant starts
        if self._is_terminated:
            return

        await self.initialize()

    async def terminate(self) -> None:
        """Close both connections; any retry still waiting gives up."""
        self._is_terminated = True
        self._mqtt_debouncer.async_shutdown()

        await self._aws_client.close()
        await self._api.terminate()

    async def initialize(self) -> None:
        self._build_data_mapping()

        self._create_power_supply_device()

        entry = self.config_manager.entry

        # Home Assistant only polls while something listens, and the entities don't
        # exist until the first login succeeds. Without polls, nothing would retry
        # a login that keeps failing
        entry.async_on_unload(self.async_add_listener(lambda: None))

        self.has_platforms = True
        await self.hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

        _LOGGER.info(f"Start loading {DOMAIN} integration, Entry ID: {entry.entry_id}")

        await self.async_request_refresh()

        await self._api.initialize()

        # Nothing connects to AWS after a login that failed, so count from here for
        # the watchdog. Not before or after a login that works: loading the robot
        # can be slow too, and a retry beside it would open a second connection
        if self._api.status != ConnectivityStatus.CONNECTED:
            self._aws_down_since = time.monotonic()

    def _load_signal_handlers(self) -> None:
        @callback
        def on_api_status_changed(entry_id: str, status: ConnectivityStatus) -> None:
            self.hass.async_create_task(self._on_api_status_changed(entry_id, status))

        @callback
        def on_aws_client_status_changed(
            entry_id: str, status: ConnectivityStatus
        ) -> None:
            self.hass.async_create_task(
                self._on_aws_client_status_changed(entry_id, status)
            )

        self.config_entry.async_on_unload(
            async_dispatcher_connect(
                self.hass, SIGNAL_API_STATUS, on_api_status_changed
            )
        )

        self.config_entry.async_on_unload(
            async_dispatcher_connect(
                self.hass, SIGNAL_AWS_CLIENT_STATUS, on_aws_client_status_changed
            )
        )

    def get_device_debug_data(self) -> dict[str, Any]:
        config_data = self._config_manager.get_debug_data()

        # The timer restarts when a retry ends, so this counts from the drop or
        # from the last retry, whichever came later
        aws_down_for = (
            None
            if self._aws_down_since is None
            else int(time.monotonic() - self._aws_down_since)
        )

        data = {
            "config": config_data,
            "connection": {
                "api_status": self._api.status,
                "aws_status": self._aws_client.status,
                "aws_down_seconds_since_drop_or_retry": aws_down_for,
                "reconnect_running": self._reconnect_pending,
                "reconnect_attempts": self._reconnection_attempts,
                "reauth_in_progress": self._reauth_in_progress,
            },
            "api": self.api_data,
            "aws_client": self._aws_client.data,
        }

        return data

    def get_shareable_debug_data(self) -> dict[str, Any]:
        """Return the debug data without what identifies the user."""
        data: dict[str, Any] = redact_data(
            self.get_device_debug_data(),
            (
                self._config_manager.motor_unit_serial,
                self._config_manager.serial_number,
                self._config_manager.config_data.username,
            ),
            self._aws_client.network_name,
        )

        return data

    def get_device(self) -> DeviceInfo:
        """Return the robot, which connects to the cloud through the power supply."""
        return DeviceInfo(**self.get_device_fields())

    def get_device_fields(self) -> dict[str, Any]:
        """
        Return the robot's device fields as a plain dict.

        Home Assistant 2026.12 deprecated reading or unpacking a DeviceInfo like
        a mapping. The integration reads and registers devices from this dict,
        and wraps it in a DeviceInfo only for the entities.
        """
        data = self.api_data

        versions = self.aws_data.get(DATA_SECTION_VERSIONS, {})
        robot_version = versions.get(DATA_VERSIONS_ROBOT, {})

        # The robot reports its hardware version as "00"; the robot type
        # (for example S4) says more about the hardware
        system_state = self.aws_data.get(DATA_SECTION_SYSTEM_STATE, {})
        robot_type = system_state.get(DATA_SYSTEM_STATE_ROBOT_TYPE)

        serial_number = self.config_manager.serial_number

        return {
            "identifiers": {(DEFAULT_NAME, serial_number)},
            "name": self.robot_name,
            "model": data.get(DATA_ROBOT_PRODUCT_DESCRIPTION),
            "model_id": data.get(DATA_ROBOT_PRODUCT_NAME),
            "manufacturer": MANUFACTURER,
            "serial_number": serial_number,
            "hw_version": robot_type,
            "sw_version": robot_version.get(DATA_VERSIONS_ROBOT_SW),
            "configuration_url": CONFIGURATION_URL,
        }

    def get_power_supply_device(self) -> DeviceInfo:
        """Return the power supply, which holds the Wi-Fi and cloud connection."""
        return DeviceInfo(**self.get_power_supply_device_fields())

    def get_power_supply_device_fields(self) -> dict[str, Any]:
        """Return the power supply's device fields as a plain dict."""
        versions = self.aws_data.get(DATA_SECTION_VERSIONS, {})
        pws_version = versions.get(DATA_VERSIONS_PWS, {})

        # "00" is the only hardware version seen so far and tells the user
        # nothing, so leave the field empty
        hw_version = pws_version.get(DATA_VERSIONS_PWS_HW)
        if hw_version == "00":
            hw_version = None

        return {
            "identifiers": {(DEFAULT_NAME, self._power_supply_id)},
            "name": f"{self.robot_name} Power Supply",
            "manufacturer": MANUFACTURER,
            "model": "Power Supply",
            "hw_version": hw_version,
            "sw_version": pws_version.get(DATA_VERSIONS_PWS_SW),
            "configuration_url": CONFIGURATION_URL,
        }

    def _link_robot_to_power_supply(self) -> None:
        """
        Show the robot as connected through its power supply.

        The link is set by device ID once both devices exist, not with
        `via_device` in the robot's device info, which Home Assistant 2026.11
        deprecated (it stops working in 2027.8).
        """
        device_registry = dr.async_get(self.hass)
        devices: dict[tuple[str, str | None], dr.DeviceEntry] = {
            identifier: device
            for device in dr.async_entries_for_config_entry(
                device_registry, self.config_manager.entry.entry_id
            )
            for identifier in device.identifiers
        }

        robot = devices.get((DEFAULT_NAME, self.config_manager.serial_number))
        power_supply = devices.get((DEFAULT_NAME, self._power_supply_id))

        if robot is None or power_supply is None:
            return

        if robot.via_device_id != power_supply.id:
            device_registry.async_update_device(robot.id, via_device_id=power_supply.id)

    @property
    def _power_supply_id(self) -> str:
        return f"{self.config_manager.serial_number}_power_supply"

    def _create_power_supply_device(self) -> None:
        """Create the power supply before the robot device that links to it."""
        device_registry = dr.async_get(self.hass)

        device_registry.async_get_or_create(
            config_entry_id=self.config_manager.entry.entry_id,
            **self.get_power_supply_device_fields(),
        )

    def find_device(self, identifiers: set[tuple[str, str]]) -> dr.DeviceEntry | None:
        """
        Return this entry's device with any of the identifiers.

        Since Home Assistant 2026.11 a device belongs to one config entry, so two
        entries for the same robot each get their own copy of its devices. A
        lookup by identifiers alone can return the other entry's copy, which has
        none of this entry's entities.
        """
        device_registry = dr.async_get(self.hass)
        devices = dr.async_entries_for_config_entry(
            device_registry, self.config_manager.entry.entry_id
        )

        return next(
            (device for device in devices if device.identifiers & identifiers), None
        )

    def _update_device_registry(self) -> None:
        """Copy the product and versions onto the devices once they load."""
        device_registry = dr.async_get(self.hass)

        for fields in (
            self.get_power_supply_device_fields(),
            self.get_device_fields(),
        ):
            device = self.find_device(fields["identifiers"])

            if device is None:
                continue

            changes: dict[str, Any] = {
                key: fields.get(key)
                for key in (
                    "model",
                    "model_id",
                    "hw_version",
                    "sw_version",
                    "serial_number",
                )
                if fields.get(key) is not None
                and getattr(device, key) != fields.get(key)
            }

            if changes:
                device_registry.async_update_device(device.id, **changes)

    async def _on_api_status_changed(
        self, entry_id: str, status: ConnectivityStatus
    ) -> None:
        if entry_id != self._config_manager.entry_id:
            return

        if status == ConnectivityStatus.CONNECTED:
            self._reconnection_attempts = 0  # Reset backoff counter on success
            self._reauth_in_progress = False

            await self._api.update()

            # The entry was unloaded during those requests
            if self._is_terminated:
                return

            await self._aws_client.update_api_data(self.api_data)

            await self._aws_client.initialize()

        elif status in [
            ConnectivityStatus.FAILED,
            ConnectivityStatus.INVALID_CREDENTIALS,
            ConnectivityStatus.EXPIRED_TOKEN,
        ]:
            if status == ConnectivityStatus.EXPIRED_TOKEN:
                await self._start_reauth_if_needed()
            await self._handle_connection_failure()

    async def _start_reauth_if_needed(self) -> None:
        if self._reauth_in_progress:
            return

        entry = self.config_manager.entry

        try:
            entry.async_start_reauth(self.hass)
            self._reauth_in_progress = True
            _LOGGER.warning("Started Home Assistant reauthentication flow")
        except Exception as ex:
            _LOGGER.error(f"Failed to start Home Assistant reauthentication flow: {ex}")

    async def _on_aws_client_status_changed(
        self, entry_id: str, status: ConnectivityStatus
    ) -> None:
        if entry_id != self._config_manager.entry_id:
            return

        if status.is_disconnected():
            if self._aws_down_since is None:
                self._aws_down_since = time.monotonic()

        else:
            self._aws_down_since = None

        if status == ConnectivityStatus.CONNECTED:
            self._cloud_lost_since = None

        elif self._cloud_lost_since is None:
            self._cloud_lost_since = time.monotonic()

        if status == ConnectivityStatus.CONNECTED:
            self._reconnection_attempts = 0  # Reset backoff counter on success
            await self._aws_client.update()

        if status in [ConnectivityStatus.FAILED, ConnectivityStatus.NOT_CONNECTED]:
            await self._handle_connection_failure()

    def _on_mqtt_data_update(self) -> None:
        """Callback when MQTT data is updated - with max delay safety net."""
        if self.hass is None:
            return

        now = datetime.now().timestamp()
        time_since_last = now - self._last_mqtt_refresh

        # Safety net: force refresh if waited too long
        if time_since_last >= self._max_mqtt_delay:
            self._last_mqtt_refresh = now
            # Use call_soon_threadsafe to schedule from a different thread
            self.hass.loop.call_soon_threadsafe(
                lambda: self.hass.async_create_task(self.async_request_refresh())
            )

        else:
            # Normal debounced call
            self.hass.loop.call_soon_threadsafe(
                lambda: self.hass.async_create_task(self._mqtt_debouncer.async_call())
            )

    async def _debounced_mqtt_refresh(self) -> None:
        """Execute coordinator refresh - called by debouncer after cooldown."""
        self._last_mqtt_refresh = datetime.now().timestamp()
        await self.async_request_refresh()
        _LOGGER.debug("Executed debounced MQTT refresh")

    async def _handle_connection_failure(self) -> None:
        # One retry at a time; the watchdog starts another if this one fails
        if self._reconnect_pending:
            _LOGGER.debug("Reconnection already under way")
            return

        self._reconnect_pending = True

        try:
            await self._reconnect()

        finally:
            self._reconnect_pending = False

            # Give the new connection time to come up before the watchdog acts
            if self._aws_down_since is not None:
                self._aws_down_since = time.monotonic()

    async def _reconnect(self) -> None:
        await self._aws_client.terminate()

        # Calculate exponential backoff: 1min, 2min, 4min, 8min, 15min (max)
        backoff_minutes = min(
            2**self._reconnection_attempts, RECONNECT_BACKOFF_MAX.total_seconds() / 60
        )
        backoff_interval = timedelta(minutes=backoff_minutes)

        self._reconnection_attempts += 1

        _LOGGER.warning(
            f"Connection failure - reconnection attempt #{self._reconnection_attempts}, "
            f"waiting {backoff_minutes} minute(s) before retry"
        )

        await sleep(backoff_interval.total_seconds())

        # The entry was unloaded during the wait. Logging in now would open a
        # connection that nothing closes
        if self._is_terminated:
            _LOGGER.debug("Integration unloaded, reconnection cancelled")
            return

        await self._api.initialize()

    async def _async_update_data(self) -> dict[str, Any]:
        """
        Fetch parameters from API endpoint.

        This is the place to pre-process the parameters to lookup tables
        so entities can quickly look up their parameters.
        """
        self._reconnect_if_stuck()

        try:
            api_connected = self._api.status == ConnectivityStatus.CONNECTED
            aws_client_connected = (
                self._aws_client.status == ConnectivityStatus.CONNECTED
            )

            is_ready = api_connected and aws_client_connected

            if is_ready:
                now = datetime.now().timestamp()

                if now - self._last_update_api >= UPDATE_API_INTERVAL.total_seconds():
                    await self._api.update()

                    self._last_update_api = now

                if now - self._last_update_ws >= UPDATE_WS_INTERVAL.total_seconds():
                    await self._aws_client.update()

                    self._last_update_ws = now

                self._set_system_status_details()

                await self._check_robot_offline()

                self._update_device_registry()
                self._link_robot_to_power_supply()

            return {}

        except Exception as err:
            raise UpdateFailed(f"Error communicating with API: {err}")

    async def _check_robot_offline(self) -> None:
        """
        Raise a repair once the power supply has been offline for a day.

        The robot keeps cleaning on its own schedule while it is offline, so
        nothing else tells the user that Home Assistant has lost it. The start
        time is stored, as a restart would otherwise begin the day again.
        """
        is_connected = self.aws_data.get(DATA_SECTION_IS_CONNECTED, {}).get(
            DATA_IS_CONNECTED
        )

        # Nothing has loaded yet since the restart, so keep what is stored
        if is_connected is None:
            return

        offline_since = self.config_manager.offline_since

        if is_connected:
            if offline_since is not None:
                await self.config_manager.update_offline_since(None)

            async_delete_offline_issue(self.hass, self.config_manager.entry.entry_id)
            return

        now = dt_util.utcnow().timestamp()

        if offline_since is None:
            await self.config_manager.update_offline_since(now)
            return

        if now - offline_since < ROBOT_OFFLINE_ALERT_AFTER.total_seconds():
            return

        since = dt_util.as_local(dt_util.utc_from_timestamp(offline_since))

        ir.async_create_issue(
            self.hass,
            DOMAIN,
            offline_issue_id(self.config_manager.entry.entry_id),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_ROBOT_OFFLINE,
            translation_placeholders={
                "name": self.robot_name,
                "since": since.strftime("%Y-%m-%d %H:%M"),
            },
        )

    def _reconnect_if_stuck(self) -> None:
        """
        Start a retry if the AWS connection has been down too long without one.

        Some ways the connection ends start no retry: AWS closing it leaves
        the client DISCONNECTED, which then ignores later failures, and a
        failure while a retry runs is dropped. Without this, commands stay
        unsent until the integration reloads.
        """
        if self._reconnect_pending or self._reauth_in_progress:
            return

        if self._aws_down_since is None:
            return

        down_for = time.monotonic() - self._aws_down_since

        if down_for < AWS_RECONNECT_GRACE.total_seconds():
            return

        _LOGGER.warning(
            f"AWS IoT connection down for {int(down_for)} seconds with no retry, "
            f"Status: {self._aws_client.status}, reconnecting"
        )

        self._aws_down_since = time.monotonic()

        self.config_entry.async_create_background_task(
            self.hass,
            self._handle_connection_failure(),
            "mydolphin_plus_aws_reconnect",
        )

    def _build_data_mapping(self) -> None:
        data_mapping = {
            slugify(DATA_KEY_STATUS): self._get_status_data,
            slugify(DATA_KEY_RSSI): self._get_rssi_data,
            slugify(DATA_KEY_NETWORK_NAME): self._get_network_name_data,
            slugify(DATA_KEY_CLEAN_MODE): self._get_clean_mode_data,
            slugify(DATA_KEY_POWER_SUPPLY_STATUS): self._get_power_supply_status_data,
            slugify(DATA_KEY_ROBOT_STATUS): self._get_robot_status_data,
            slugify(DATA_KEY_ROBOT_TYPE): self._get_robot_type_data,
            slugify(DATA_KEY_CYCLE_COUNT): self._get_cycle_count_data,
            slugify(DATA_KEY_VACUUM): self._get_vacuum_data,
            slugify(DATA_KEY_REMOTE): self._get_remote_data,
            slugify(DATA_KEY_LED_MODE): self._get_led_mode_data,
            slugify(DATA_KEY_LED): self._get_led_data,
            slugify(DATA_KEY_LED_INTENSITY): self._get_led_intensity_data,
            slugify(DATA_KEY_FILTER_STATUS): self._get_filter_status_data,
            slugify(
                DATA_KEY_RESET_FILTER_INDICATOR
            ): self._get_reset_filter_indicator_data,
            slugify(DATA_KEY_CYCLE_TIME): self._get_cycle_time_data,
            slugify(DATA_KEY_CYCLE_TIME_LEFT): self._get_cycle_time_left_data,
            slugify(DATA_KEY_AWS_BROKER): self._get_aws_broker_data,
            slugify(
                DATA_KEY_POWER_SUPPLY_CONNECTION
            ): self._get_power_supply_connection_data,
            slugify(DATA_KEY_ROBOT_ERROR): self._get_robot_error_data,
            slugify(DATA_KEY_PWS_ERROR): self._get_pws_error_data,
            slugify(DYNAMIC_DESCRIPTION_TEMPERATURE): self._get_temperature_data,
        }

        self._data_mapping = data_mapping

        _LOGGER.debug(f"Data retrieval mapping created, Mapping: {self._data_mapping}")

    def get_data(self, entity_description: EntityDescription) -> dict[str, Any] | None:
        result = None

        try:
            handler = self._data_mapping.get(entity_description.key)

            if handler is None:
                _LOGGER.error(
                    f"Handler was not found for {entity_description.key}, Entity Description: {entity_description}"
                )

            elif self._system_details.is_updated:
                result = handler(entity_description)

        except Exception as ex:
            exc_type, exc_obj, tb = sys.exc_info()
            line_number = tb.tb_lineno if tb else None

            _LOGGER.error(
                f"Failed to extract data for {entity_description}, Error: {ex}, Line: {line_number}"
            )

        return result

    def get_device_action(
        self, entity_description: EntityDescription, action_key: str
    ) -> DeviceAction:
        device_data = self.get_data(entity_description) or {}
        actions: dict[str, DeviceAction] = device_data[ATTR_ACTIONS]

        return actions[action_key]

    def _get_status_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.calculated_state

        result = {
            ATTR_STATE: None if state is None else state.lower(),
            ATTR_ATTRIBUTES: self._system_details.data,
        }

        return result

    def _get_rssi_data(self, _entity_description: EntityDescription) -> dict[str, Any]:
        debug = self.aws_data.get(DATA_SECTION_DEBUG, {})
        state = debug.get(DATA_DEBUG_WIFI_RSSI, 0)

        result = {ATTR_STATE: state}

        return result

    def _get_temperature_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        dynamic = self.aws_data.get(DATA_SECTION_DYNAMIC, {})
        iot_response = dynamic.get(DYNAMIC_TYPE_IOT_RESPONSE, {})
        temperature_int = iot_response.get(DYNAMIC_DESCRIPTION_TEMPERATURE, 0)

        state_str = str(temperature_int)
        state_str_fixed = f"{state_str[:2]}.{state_str[2:].ljust(2, '0')}"
        state = float(state_str_fixed)

        result = {ATTR_STATE: state}

        return result

    def _get_network_name_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        wifi = self.aws_data.get(DATA_SECTION_WIFI, {})
        net_name = wifi.get(DATA_WIFI_NETWORK_NAME)

        result = {ATTR_STATE: net_name}

        return result

    def _get_clean_mode_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        cycle_info = self.aws_data.get(DATA_SECTION_CYCLE_INFO, {})
        cleaning_mode = cycle_info.get(DATA_CYCLE_INFO_CLEANING_MODE, {})
        mode = cleaning_mode.get(ATTR_MODE, CleanModes.REGULAR)

        result = {ATTR_STATE: mode}

        return result

    def _get_power_supply_status_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.power_unit_state.lower()

        result = {ATTR_STATE: None if state is None else state.lower()}

        return result

    def _get_robot_status_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.robot_state.lower()

        result = {ATTR_STATE: None if state is None else state.lower()}

        return result

    def _get_robot_type_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.robot_type

        result = {ATTR_STATE: state}

        return result

    def _get_cycle_count_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.turn_on_count

        result = {ATTR_STATE: state}

        return result

    def _get_vacuum_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        cycle_info = self.aws_data.get(DATA_SECTION_CYCLE_INFO, {})
        cleaning_mode = cycle_info.get(DATA_CYCLE_INFO_CLEANING_MODE, {})
        mode = cleaning_mode.get(ATTR_MODE, CleanModes.REGULAR)

        state = self._system_details.vacuum_state

        result = {
            ATTR_STATE: state,
            ATTR_ATTRIBUTES: {ATTR_MODE: mode},
            ATTR_ACTIONS: {
                VacuumService.START: self._vacuum_start,
                VacuumService.PAUSE: self._vacuum_pause,
                VacuumService.STOP: self._vacuum_pause,
                VacuumService.SET_FAN_SPEED: self._set_cleaning_mode,
                VacuumService.RETURN_TO_BASE: self._pickup,
            },
        }

        return result

    def _get_remote_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        state = self._system_details.is_manual_mode
        activity = self._system_details.activity

        result = {
            ATTR_IS_ON: state,
            ATTR_ATTRIBUTES: {RemoteServiceArgument.ACTIVITY: activity},
            ATTR_ACTIONS: {
                RemoteService.SEND_COMMAND: self._set_joystick_mode,
                SERVICE_TURN_OFF: self._exit_joystick_mode,
            },
        }

        return result

    def _get_led_mode_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        led = self.aws_data.get(DATA_SECTION_LED, {})
        led_mode = str(led.get(DATA_LED_MODE, LED_MODE_BLINKING))

        result = {
            ATTR_STATE: led_mode,
            ATTR_ICON: ICON_LED_MODES.get(led_mode, LED_MODE_ICON_DEFAULT),
            ATTR_ACTIONS: {SERVICE_SELECT_OPTION: self._set_led_mode},
        }

        return result

    def _get_led_data(self, _entity_description: EntityDescription) -> dict[str, Any]:
        led = self.aws_data.get(DATA_SECTION_LED, {})
        led_enable = led.get(DATA_LED_ENABLE, DEFAULT_ENABLE)

        result = {
            ATTR_IS_ON: led_enable,
            ATTR_ACTIONS: {
                SERVICE_TURN_ON: self._set_led_enabled,
                SERVICE_TURN_OFF: self._set_led_disabled,
            },
        }

        return result

    def _get_led_intensity_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        led = self.aws_data.get(DATA_SECTION_LED, {})
        led_intensity = led.get(DATA_LED_INTENSITY, DEFAULT_LED_INTENSITY)

        result = {
            ATTR_STATE: led_intensity,
            ATTR_ACTIONS: {
                NumberService.SET_VALUE: self._set_led_intensity,
            },
        }

        return result

    def _get_filter_status_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        filter_bag_indication = self.aws_data.get(
            DATA_SECTION_FILTER_BAG_INDICATION, {}
        )
        filter_state = filter_bag_indication.get(CONF_STATE, -1)
        reset_fbi = filter_bag_indication.get(
            DATA_FILTER_BAG_INDICATION_RESET_FBI, False
        )
        state = None

        for state_name in FILTER_BAG_STATUS:
            state_range = FILTER_BAG_STATUS[state_name]
            state_range_min = int(state_range[0])
            state_range_max = int(state_range[1])

            is_in_range = state_range_max >= filter_state >= state_range_min

            if is_in_range:
                state = state_name
                break

        result = {
            ATTR_STATE: state,
            ATTR_ATTRIBUTES: {
                ATTR_RESET_FBI: reset_fbi,
                ATTR_STATUS: filter_state,
            },
            ATTR_ICON: None if state is None else FILTER_BAG_ICONS.get(state),
        }

        return result

    def _get_reset_filter_indicator_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        filter_bag_indication = self.aws_data.get(
            DATA_SECTION_FILTER_BAG_INDICATION, {}
        )
        filter_state = filter_bag_indication.get(CONF_STATE, -1)
        reset_fbi = filter_bag_indication.get(
            DATA_FILTER_BAG_INDICATION_RESET_FBI, False
        )

        result = {
            ATTR_ATTRIBUTES: {
                ATTR_RESET_FBI: reset_fbi,
                ATTR_STATUS: filter_state,
            },
            ATTR_ACTIONS: {
                ButtonService.PRESS: self._reset_filter_indicator,
            },
        }

        return result

    def _get_cycle_time_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        cycle_info = self.aws_data.get(DATA_SECTION_CYCLE_INFO, {})
        cleaning_mode = cycle_info.get(DATA_CYCLE_INFO_CLEANING_MODE, {})

        cycle_time_minutes = cleaning_mode.get(
            DATA_CYCLE_INFO_CLEANING_MODE_DURATION, 0
        )

        attributes = {}

        if not cycle_time_minutes:
            cycle_time_minutes = None
            cycle_time_hours = None

        else:
            cycle_time = timedelta(minutes=cycle_time_minutes)
            cycle_time_hours = int(cycle_time / timedelta(hours=1))

            cycle_start_time_ts = cycle_info.get(
                DATA_CYCLE_INFO_CLEANING_MODE_START_TIME, 0
            )
            cycle_start_time = self._get_date_time_from_timestamp(cycle_start_time_ts)

            attributes[ATTR_START_TIME] = cycle_start_time

        icon = self._get_hour_icon(cycle_time_hours)

        result = {
            ATTR_STATE: cycle_time_minutes,
            ATTR_ATTRIBUTES: attributes,
            ATTR_ICON: icon,
            ATTR_ACTIONS: {
                NumberService.SET_VALUE: self._set_cycle_time,
            },
        }

        return result

    def _get_cycle_time_left_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        calculated_state = self._system_details.calculated_state

        cycle_info = self.aws_data.get(DATA_SECTION_CYCLE_INFO, {})
        cleaning_mode = cycle_info.get(DATA_CYCLE_INFO_CLEANING_MODE, {})

        cycle_time = cleaning_mode.get(DATA_CYCLE_INFO_CLEANING_MODE_DURATION, 0)
        cycle_time_in_seconds = cycle_time * 60

        cycle_start_time_ts = cycle_info.get(
            DATA_CYCLE_INFO_CLEANING_MODE_START_TIME, 0
        )
        cycle_start_time = self._get_date_time_from_timestamp(cycle_start_time_ts)

        now = datetime.now()
        now_ts = now.timestamp()

        expected_cycle_end_time_ts = cycle_time_in_seconds + cycle_start_time_ts
        expected_cycle_end_time = self._get_date_time_from_timestamp(
            expected_cycle_end_time_ts
        )

        state: float = 0
        seconds_left = 0
        state_hours = None

        if (
            calculated_state == CalculatedState.CLEANING
            and expected_cycle_end_time_ts > now_ts
        ):
            seconds_left = expected_cycle_end_time_ts - now_ts

        if seconds_left > 0:
            state = timedelta(seconds=seconds_left).total_seconds()
            state_hours = int((expected_cycle_end_time - now) / timedelta(hours=1))

        icon = self._get_hour_icon(state_hours)

        result = {
            ATTR_STATE: state,
            ATTR_ATTRIBUTES: {
                ATTR_START_TIME: cycle_start_time,
                ATTR_EXPECTED_END_TIME: expected_cycle_end_time,
            },
            ATTR_ICON: icon,
        }

        return result

    def _get_aws_broker_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        is_on = self._aws_client.status == ConnectivityStatus.CONNECTED

        result = {
            ATTR_IS_ON: is_on,
            ATTR_ATTRIBUTES: {ATTR_STATUS: self._aws_client.status},
        }

        return result

    def _get_power_supply_connection_data(
        self, _entity_description: EntityDescription
    ) -> dict[str, Any]:
        """
        Return whether the power supply is connected to the Maytronics cloud.

        AWS Broker is Home Assistant's own connection to AWS IoT. This is the
        power supply's, so it can be off while AWS Broker is on. The robot
        itself can be off while this is on.
        """
        is_connected = self.aws_data.get(DATA_SECTION_IS_CONNECTED, {})

        return {ATTR_IS_ON: is_connected.get(DATA_IS_CONNECTED)}

    def _get_robot_error_data(
        self, entity_description: EntityDescription
    ) -> dict[str, Any]:
        result = self._get_error_code(entity_description, DATA_SECTION_ROBOT_ERROR)

        return result

    def _get_pws_error_data(
        self, entity_description: EntityDescription
    ) -> dict[str, Any]:
        result = self._get_error_code(entity_description, DATA_SECTION_PWS_ERROR)

        return result

    def _get_error_code(
        self, entity_description: EntityDescription, data_section_key: str
    ) -> dict[str, Any]:
        data = self.aws_data

        system_state = data.get(DATA_SECTION_SYSTEM_STATE, {})
        turn_on_count = system_state.get(DATA_SYSTEM_STATE_TURN_ON_COUNT, 0)

        error_section = data.get(data_section_key, {})
        error_code = error_section.get(DATA_ERROR_CODE, 0)
        error_turn_on_count = error_section.get(DATA_ERROR_TURN_ON_COUNT, 0)

        state = 0

        if error_turn_on_count == turn_on_count:
            state = error_code

        icon = entity_description.icon

        if state not in ERROR_CLEAN_CODES:
            icon = f"{icon}-alert"

        result = {ATTR_STATE: state, ATTR_ICON: icon}

        return result

    async def _set_cleaning_mode(
        self, _entity_description: EntityDescription, fan_speed: str
    ) -> None:
        data = self._get_vacuum_data(_entity_description)
        attributes = data[ATTR_ATTRIBUTES]
        mode = attributes.get(ATTR_MODE)

        _LOGGER.debug(f"Change cleaning mode, State: {mode}, New: {fan_speed}")

        if mode != fan_speed:
            self._aws_client.set_cleaning_mode(fan_speed)

    async def _set_led_mode(
        self, _entity_description: EntityDescription, option: str
    ) -> None:
        _LOGGER.debug(f"Change led mode, New: {option}")

        value = int(option)

        self._aws_client.set_led_mode(value)

    async def _set_led_enabled(self, _entity_description: EntityDescription) -> None:
        _LOGGER.debug("Enable LED light")

        self._aws_client.set_led_enabled(True)

    async def _set_led_disabled(self, _entity_description: EntityDescription) -> None:
        _LOGGER.debug("Disable LED light")

        self._aws_client.set_led_enabled(False)

    async def _set_led_intensity(
        self, _entity_description: EntityDescription, intensity: float
    ) -> None:
        self._aws_client.set_led_intensity(intensity)

    async def _set_cycle_time(
        self, _entity_description: EntityDescription, cycle_time: float
    ) -> None:
        # The robot ignores a new cycle time unless it is cleaning or starting up
        if self._system_details.calculated_state not in (
            CalculatedState.CLEANING,
            CalculatedState.INIT,
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="cycle_time_needs_cleaning",
            )

        self._aws_client.set_cycle_time(int(cycle_time))

    async def _reset_filter_indicator(
        self, _entity_description: EntityDescription
    ) -> None:
        _LOGGER.debug("Reset filter bag indicator")

        self._aws_client.reset_filter_indicator()

    async def _pickup(self, _entity_description: EntityDescription) -> None:
        _LOGGER.debug("Pickup vacuum")

        self._aws_client.pickup()

    async def _vacuum_start(
        self, _entity_description: EntityDescription, _state: VacuumActivity | None
    ) -> None:
        _LOGGER.debug("Start vacuum")

        data = self._get_vacuum_data(_entity_description)
        attributes = data[ATTR_ATTRIBUTES]
        mode = attributes.get(ATTR_MODE, CleanModes.REGULAR)

        self._aws_client.set_cleaning_mode(mode)

    async def _vacuum_pause(
        self, _entity_description: EntityDescription, state: VacuumActivity | None
    ) -> None:
        _LOGGER.debug(f"Pause vacuum, State: {state}")

        # Docked also covers a robot that is programming, and one that was just
        # started, so read the latest report and allow for one still to come
        system_state = self.aws_data.get(DATA_SECTION_SYSTEM_STATE, {})

        if (
            state != VacuumActivity.DOCKED
            or system_state.get(DATA_SYSTEM_STATE_PWS_STATE) in RUNNING_STATES
            or self._aws_client.was_just_started
        ):
            self._aws_client.pause()

    async def _exit_joystick_mode(self, _entity_description: EntityDescription) -> None:
        _LOGGER.debug("Exit joystick mode")

        # A running robot may be in manual mode without us knowing, after a restart
        # or a lost command, so tell it to leave whatever the remote shows
        if self._system_details.power_unit_state in RUNNING_STATES:
            self._aws_client.exit_joystick_mode()

    async def _set_joystick_mode(
        self, _entity_description: EntityDescription, activity: str
    ) -> None:
        _LOGGER.debug("Set joystick mode")

        if self._system_details.power_unit_state not in RUNNING_STATES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="manual_control_needs_running",
            )

        self._aws_client.set_joystick_mode(JoystickDirection(activity))

    def _set_system_status_details(self) -> None:
        updated = self._system_details.update(self.aws_data)

        if updated:
            self._can_load_components = True

            _LOGGER.debug(
                f"System status recalculated, "
                f"Calculated State: {self._system_details.calculated_state}, "
                f"Main Unit State: {self._system_details.power_unit_state}, "
                f"Robot State: {self._system_details.robot_state}"
            )

    @staticmethod
    def _get_date_time_from_timestamp(timestamp: float) -> datetime:
        result = datetime.fromtimestamp(timestamp)

        return result

    @staticmethod
    def _get_hour_icon(current_hour: int | None) -> str:
        if current_hour is None:
            icon = CLOCK_HOURS_NONE

        else:
            if current_hour > 11:
                current_hour = current_hour - 12

            if current_hour >= len(CLOCK_HOURS_TEXT):
                current_hour = 0

            hour_text = CLOCK_HOURS_TEXT[current_hour]
            icon = "".join([CLOCK_HOURS_ICON, hour_text])

        return icon
