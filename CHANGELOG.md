# Changelog

## 1.4.2b3

- The robot no longer stays missing when Maytronics or your internet is down for more than a minute while Home Assistant starts. The integration tried twice, then not again until you reloaded it. Now it keeps trying
- A command that can't be sent shows an error, for example because Home Assistant has just lost its connection to the Maytronics cloud. Before, Start could look like it worked while nothing was sent. An automation stops at the error unless the step has `continue_on_error: true`
- The entities become unavailable once Home Assistant has been disconnected from the Maytronics cloud for 5 minutes, except AWS Broker, which shows that connection. They used to keep their last state. Shorter drops are normal and don't change them. Home Assistant skips commands to an unavailable robot without an error, so an automation carries on. The README shows how to check for that
- If an automation acts when the robot becomes Docked, it can also run when the robot comes back from unavailable. Add `not_from: unavailable` to its trigger to prevent that
- The diagnostics download and debug logs no longer show your Wi-Fi network name in a list of details that the power supply sends. v1.4.1 hid the name everywhere else, but missed this list. The whole list is hidden now, as it also has a hardware code. If you posted diagnostics or a debug log from an older version, you may want to edit it
- All of the code is now checked for mistakes in how it handles the robot's data, such as using a value that isn't there. That touched almost every part of the integration, so please report anything that no longer works. Nothing should look or behave differently, apart from the other changes listed here
- A few errors in the log say what went wrong, such as `The web session is closed`, instead of `'NoneType' object has no attribute 'get'`
- Version numbers no longer start with a `v`. Updates work as before
- Releases no longer include `mydolphin_plus.zip`. To install by hand, download the source code from the release and copy the folder as the README describes

## v1.4.1

- The diagnostics download no longer shows your Wi-Fi network name. It was hidden in the robot's data, but still there as the state of the Network Name sensor
- The log no longer shows the robot's serial numbers or your Wi-Fi network name. Debug logs always showed them, and so did some warnings and errors, such as when the robot's cloud rejected a message. If you posted a log or diagnostics from an older version, you may want to edit it. Error messages from Maytronics are mostly still logged as they arrive, so check a log before you post it
- If you set the robot up before login codes replaced the password, the diagnostics and debug logs no longer show the old login tokens, which are still stored
- A message from the robot's cloud that isn't valid text is logged and skipped, instead of raising an error
- Some versions are published as a beta first, to try them on real robots. The README explains how to get them; unless you ask for betas, you stay on normal releases
- Stop the warnings that Home Assistant 2027.1 logs about old names for the vacuum, remote, number and button actions, such as `The deprecated constant SERVICE_START was used from mydolphin_plus` (they stop working in 2028.2)

## v1.4.0

- Needs Home Assistant 2026.11 or newer, the first version with the built-in Marketplace. v1.3.1 is the last version for older ones
- The English instructions for four robot errors and four power supply errors no longer show garbled text, such as "doesnâ€™t" for "doesn't"

## v1.3.1

- Entities keep their IDs when you remove the robot and add it again within 30 days, as switching to this version in the Marketplace makes you do. Picking an area for a device in the last step of the setup could change their IDs, which broke dashboards and automations. It still can if you had renamed the entity or its device, so the README says to set names and areas later

## v1.3.0

- The manual control `remote` now shows whether the robot is in manual mode. It was always `unknown`, and turning it off never told the robot to leave manual mode. It goes back to `off` when the robot stops, or 10 seconds after the last command, which is when the robot leaves manual mode by itself
- Using the manual control while the robot isn't running shows an error that says to start it first. Before, only the log showed it
- The manual control `remote` is now called Manual Control, so it can't be mistaken for the vacuum, which has the same name. Existing entity IDs don't change; new installs in English get `remote.{robot_name}_manual_control`
- Home Assistant raises a repair when the robot's power supply has been offline for 24 hours. The robot keeps cleaning on its own schedule while it's offline, so this was easy to miss. The repair clears itself once the robot is back. The 24 hours start when Home Assistant first sees the robot offline, and restarting doesn't reset them
- Reconnecting reuses the same web session instead of opening another one each time, and unloading the integration releases it
- Changes show sooner, such as Docked after you press Pause. Home Assistant could hold back the robot's report for 10 seconds after a command; now it shows about 2 seconds after the report arrives
- Unloading or reloading the integration while it logs in, connects or waits to reconnect no longer leaves a second connection running in the background
- The integration can be reloaded, disabled or removed while Home Assistant is still starting. This could fail with `Config entry was never loaded!`
- The README has a new section, What to Expect, about behaviour that looks like a fault but isn't, such as a clean starting when you choose a mode. The examples that chose a mode and then pressed start are corrected, as start could send the old mode
- The vacuum supports Stop, which ends the clean as Pause does. Cards that always show a Stop button, such as Vacuum Card, got an error from it
- The README explains how to set up Vacuum Card
- Pause works in the few seconds after a start, before the vacuum shows it, and while the power supply is programming. It did nothing then, so the robot went on cleaning
- Ready to install from the Marketplace: the integration has its own icon, says which categories it belongs to, and sends help links and bug reports to this repository

## v1.2.0

- Link the robot to its power supply by device ID instead of with `via_device`, which Home Assistant 2026.11 deprecated (it stops working in 2027.8). Removes the `calls device_registry.async_get_or_create with a deprecated via_device parameter` warning at startup
- Stop the seven `DeviceInfo` warnings at startup on Home Assistant 2026.12, where reading device info like a dictionary is deprecated (it stops working in 2027.12)
- Entities no longer log `Failed to update ..., Error: 'NoneType' object is not iterable, Line: 158` at startup. An entity could update before the robot's details had loaded, and the update then tried to read data that did not exist yet; it now waits for the data, still showing the robot going offline
- Point the documentation link, issue tracker and changelog link at `sebr/dolphin-robot-home-assistant`. Home Assistant's warnings about the integration told users to report bugs to `sh00t2kill/dolphin-robot`

## v1.1.0 to v1.1.3

- Log the reason when a connection status repeats, for both the Maytronics API and AWS IoT; the check was inverted, so repeated failures logged only `Status is Failed to access API` with no cause
- Setup and reauthentication no longer report a valid login code as invalid when Maytronics refuses the account request (for example HTTP 403 from `authenticate-user`). The flow returns to the email step with a clear error so you can request a new code, since an accepted code cannot be used twice. A login session Cognito no longer accepts also returns to the email step. A Cognito network fault, server error or throttling keeps the code step with `cannot_connect` so you can retry the same code
- Add `Reset Filter Indicator` button entity that sends the filter bag indicator reset (`resetFbi`) to the robot, so the indicator can be cleared from Home Assistant after cleaning the filter

## v1.0.26

- Keep the stored Cognito login when a token refresh fails for a network, DNS, timeout or other non-authentication reason; only an explicit `NotAuthorizedException` requires reauthentication (#296)
- On an HTTP 401 from the Maytronics API, refresh the IdToken and retry the request once instead of clearing the login
- Fix starting the Home Assistant reauthentication flow (`async_start_reauth` is a callback, not a coroutine)
- Use vacuum `activity` instead of `state` for start and pause actions (Home Assistant 2026.x forward compatibility)
- Align HACS metadata with the integration manifest: Cloud Push `iot_class` and minimum Home Assistant 2026.1.0
- Correct `vacuum_state` return type to `VacuumActivity` in system details
- Schedule connectivity status handlers with `hass.async_create_task` instead of `loop.create_task().__await__()`
- Remove unused legacy schedule service schema module

## v1.0.26b3

- Fix pause control so active robots send the power-off command instead of only acting while docked
- Update config entry unload and removal handling for newer Home Assistant lifecycle behavior
- Remove deprecated config flow connection class usage and rely on manifest `iot_class`
- Use Home Assistant's managed options flow config entry access
- Add French translation support
- Fix AWS credential refresh when the last fetch timestamp is missing

## v1.0.26b2

- Preserve stored Cognito tokens across Home Assistant restarts when cached AWS IoT credentials expire
- Clear only stale AWS credential cache metadata so the integration can refresh credentials without forcing reauthentication

## v1.0.26b1

- Merge pull request [#270](https://github.com/sh00t2kill/dolphin-robot/pull/270) from `yumlevi/cognito-otp-login`
- Replace login flow with Cognito OTP login flow
- Add Home Assistant native reauthentication flow for expired or invalid credentials
- Trigger linked reauth prompt when refresh token is missing/expired, including for users upgrading from versions earlier than OTP support

## v1.0.25

- Fix AWS token generation errors for users upgrading from older versions
  - Resolves "Value cannot be null. Parameter name: s" error
  - Resolves "The input is not a valid Base-64 string" error
  - Automatically fetch missing motor unit serial for upgraded installations
- Ensure token fetching works properly for all upgraded installations
- Add validation to prevent encryption of null/empty motor unit serial values
- Add validation to prevent API calls with invalid or missing AWS tokens
- Prevent clearing the motor serial number when reset_login_details
- Fix payload handling in AWS token generation when 401 errors occur
- Refactor AWSClient to include callback for real-time MQTT data updates
- Add credential validation in ConfigManager
- Enhance connectivity status handling and improve API response validation
- Add MQTT update debouncing documentation
- Add workflows and entities documentation

## v1.0.25b5

- Fix payload handling in AWS token generation when 401 errors occur
- Refactor AWSClient to include callback for real-time MQTT data updates
- Add credential validation in ConfigManager
- Enhance connectivity status handling and improve API response validation
- Add MQTT update debouncing documentation
- Add workflows and entities documentation

## v1.0.25b4

- Prevent clearing the motor serial number when reset_login_details

## v1.0.25b3

- Add validation to prevent API calls with invalid or missing AWS tokens

## v1.0.25b2

- Ensure token fetching works properly for all upgraded installations

## v1.0.25b1

- Fix AWS token generation errors for users upgrading from older versions
  - Resolves "Value cannot be null. Parameter name: s" error
  - Resolves "The input is not a valid Base-64 string" error
  - Automatically fetch missing motor unit serial for upgraded installations
- Add validation to prevent encryption of null/empty motor unit serial values

## v1.0.24

- Implement exponential backoff for reconnection attempts to prevent aggressive retries
  - Initial retry after 1 minute, increasing to 2, 4, 8, and maximum 15 minutes
  - Reduces server load during extended connection issues
- Add AWS IoT credential caching with 2-hour validity
  - Credentials are cached and reused for 1h50m after successful fetch
  - Eliminates redundant token API calls when credentials are still valid
- Implement rate limiting for token endpoint calls
  - Minimum 5-minute interval between token API requests
  - Protects against API rate limiting during recurring disconnection issues
- Reduce token API calls from ~20-30 per hour during outages to ~1 per hour maximum
- Fix excessive API calls to Maytronics token endpoint during recurring disconnections
- Fix integration-version header value

## v1.0.23

- Remove navigate service (`mydolphin_plus.navigate`)
- Remove exit navigation service (`mydolphin_plus.exit_navigation`)
- Add Remote entity allowing to control and turn off control using a virtual joystick
  - Provides virtual joystick interface for manual robot navigation
  - Supports 5 joystick directions: stop, forward, backward, left, right
  - Uses standard Home Assistant remote entity with activity feature
  - Replaces the old custom navigate services with native HA functionality
  - Enables precise manual control of robot movement via UI or automation

## v1.0.22

- Fix deprecated `battery_icon` property in vacuum entity (resolves [#249](https://github.com/sh00t2kill/dolphin-robot/issues/249))
- Add dedicated battery sensor with proper device class (`SensorDeviceClass.BATTERY`)
- Remove hardcoded battery level from vacuum entity
- Fix deprecated vacuum state constants (STATE_DOCKED, STATE_CLEANING, STATE_ERROR, STATE_RETURNING)
- Replace deprecated constants with VacuumActivity enum for Home Assistant 2026.1 compatibility
- Update imports in coordinator.py and system_details.py to use VacuumActivity
- Fix vacuum entity to use activity property instead of direct state setting (resolves [#250](https://github.com/sh00t2kill/dolphin-robot/issues/250))
- Add VacuumActivity enum support for proper vacuum state management
- Fix API response handling to prevent 'str' object has no attribute 'get' error
- Add type checking for login API response to handle string responses gracefully
- Update manifest.json with integration metadata and version bump
- Resolves deprecation warnings for Home Assistant 2026.8 compatibility

## v1.0.21

- Initialize data using `async_request_refresh` instead of `async_config_entry_first_refresh` to remove warning message
- Remove reset password parameter in configuration

## v1.0.20

- Fix navigation service schema [#223](https://github.com/sh00t2kill/dolphin-robot/issues/223)

## v1.0.19

- Adjust vacuum state to HA v2025.1 standard and support docked, cleaning, returning (cleaning + pickup mode) and error
- Replace vacuum STOP service with PAUSE service
- Refactor service declaration to use HA services instead of local

## v1.0.18

- Change interval of calling API to once an hour (instead of a minute)
- Change interval of calling publishing websocket message to every 5 minutes (instead of 30 seconds)
- Add status of connectivity - Expired Token to reset all tokens once HTTP Error 401 is being returned by the API
- Remove duplicate names of constants and duplicate storage of parameters
- Validate AWS token is being generated as valid base64 token instead retry mechanism of get token API (another deduction of calls to API from 5 to single)
- Align test API to the same standard of configuration storage of HA
- Clean entity creation / update log (no actions within logged data)

## v1.0.17

- Optimized login request and store tokens to avoid abuse of the login API

  [#221 - Thousands of requests Maytronics login API per user](https://github.com/sh00t2kill/dolphin-robot/issues/2211)

  [HA #117751 - Block older versions of custom integration mydolphin_plus since they cause crashes](https://github.com/home-assistant/core/pull/117751)

## v1.0.16

- Add email validation on setup and every startup
- Add reset account password flow from setup or configure (when integration already connected but OTP is required)
- Refactor new client initialization process to non-blocking call
- Improved log messages of status changes
- Removed vacuum actions
  - Turn on - not supported
  - Turn off - not supported
  - Pause - acts as stop, calls stop, no need for duplicate functionality
  - Toggle - Non turn on / off, no need
- Clean unused constants
- Refactor calculated status
  - Move to dedicated class
  - Adjust tests
  - Remove on state, instead introduce idle state, off state remain

| Power Supply State | Robot State                                         | Calculated State |
| ------------------ | --------------------------------------------------- | ---------------- |
| error              | \*                                                  | error            |
| \*                 | fault                                               | error            |
| holdDelay          | notConnected, programming, init. scanning, finished | holddelay        |
| holdWeekly         | notConnected, programming, init. scanning, finished | holdweekly       |
| on                 | init                                                | init             |
| on                 | programming, scanning                               | cleaning         |
| programming        | notConnected, init, scanning                        | cleaning         |
| programming        | programming                                         | programming      |
| programming        | finished                                            | off              |
| off                | \* (but fault)                                      | off              |

Unmatched matching, will be treated as off.

## v1.0.15

- Remove startup blocking call
- Improve reconnect process (cool-down between attempts)
- Handle timeouts as managed failure instead of general failure
- Ignore update request when the connection is not established
- Improved log messages of status changes

## v1.0.14

- Fix reset configuration on integration unload (HA restart)
- Fix support for temperature sensor only for M700
- Fix "detected blocking call to open inside the event loop by custom integration" error

## v1.0.13

- Fix reconnect process
- Fix threadsafe warning log messages
- Fix color more error log messages

## v1.0.13b2

- Remove typo of args in AWS client message handling

## v1.0.13b1

- Remove typo of args in AWS client message handling

## v1.0.13b0

- Add threadsafe handling for set status
- Add safe block for AWS client termination process
- Fix color mode warning on startup

## v1.0.12

- Fix light support modes warning
- Fix StrEnum warning
- Add thread safe handling for callbacks from AWS IoT client
- Remove sleep between terminating websocket connection and creating new one

## v1.0.11

- Fix IOT Broker disconnect

## v1.0.10

- Update manifest requirements to use only AWS IoT Device SDK v2
- Fix parameter of callback to the right convention
- Fix AWS IoT MQTT publish message validation and QoS
- Change clean_session parameter to start a new session on every attempt to connect
- Set the AWS Client ID to the entry ID instead of randomize on every attempt to connect
- Set message being sent while publishing empty message to empty JSON instead of empty string
- Switch publish to fully async implementation

## v1.0.9

- Upgrade AWS IoT Device SDK to v2

## v1.0.8

_Minimum HA Version: 2024.1.0b0_

- Set minimum HA version for component to 2024.1.0b0

## v1.0.7

_Minimum HA Version: 2024.1.0_

- Adjust code to HA 2024.1.0

## v1.0.6

- Redact sensitive information from diagnostic file

## v1.0.5

- Fix error while trying to parse AWS message

## v1.0.4

- Fix dynamic reporting into AWS Client data
- Fix reset data of robot type, is busy, turn on count and timezone reporting when message of pwsState doesn't contain data
- Reconnect when API returns 401 or 403 error code

## v1.0.3

- Improve AWS client connection recovery process (unsubscribe topics and disconnect before trying to connect again)
- Refactor password encryption flow
- Refactor integration loading (will be loaded only after HA is loaded, re-load will be performed immediately)
- Add to integration unload call to unsubscribe AWS client topics
- Integration setup
  - Add support for edit integration details
  - Add title to the form (Add / Edit), will set the integration name

## v1.0.2

- Breaking change: Renamed sensor of `Main Unit Status` to `Power Supply Status`
- Support for defining entities according to robot family (All, M600, M700)
- Add `Temperature` sensor for M700
- Add `Robot Error` and `Power Supply Error` sensors
  - Presents error only when related to latest cycle (if error is available in data and not related to latest, treat as no-error)
  - Fires event `mydolphin_plus_error`
- Add feature to translation tool to complete gaps of missing translations with default values surrounded by asterisks (\*)

## v1.0.1

- Breaking Change: Schedules removed (Sensors and services)
- Add clean mode number component to set cycle time (minutes) per clean mode, defaults:
  - Regular (all): 120
  - Fast mode (fast): 60
  - Floor only (floor): 120
  - Water line (water): 120
  - Ultra clean (ultra): 120
  - Pickup (pickup): 5
- Store clean mode cycle time in configuration file (per integration)
- Starting clean uses clean cycle time configuration
- Turn on / Start actions will start according to fan speed, default if not set: Regular (all)

## v1.0.0

- Fix actions (functionality, translations and attach to relevant services)
  - Turn off
  - Stop
  - Pickup (return to dock / home)
  - Set fan mode (change clean mode)
  - Navigate (integration service)
  - Stop navigation (integration service)
- Improve API test util
- Removed schedule delay / daily services (all functionality of robot available from integration, please use HA automation)

## v0.4.7

- Fix binary sensor loading
- Fix support for entities names
- Set default robot name when empty to "MyDolphin Plus"

## v0.4.6

- Italian translation by [@tigers75](https://github.com/tigers75)
- Asynchronous device loading

## v0.4.5

- Add support to translate names of all components
- Fix parameters for read temperature request

## v0.4.4

**Breaking Change**

This version changes the approach of extracting encryption key,
If the following error message available in log, please follow its instructions:

```log
ERROR (MainThread) [custom_components.mydolphin_plus.managers.config_manager] Invalid encryption key, Please follow instructions in https://github.com/sh00t2kill/dolphin-robot#invalid-token
```

**Changes:**

- Fix unknown error while setting up integration

## v0.4.3

- Jumping version

## v0.4.2

- Fix integration setup process

## v0.4.1

- Fix integration setup process

## v0.4.0

- Refactor code to support HA coordinator
- Improve reconnection when AWS Broker gets disconnected
- Remove integration options (Edit configuration)
- Improve diagnostic data
- New components
  - Sensor: Clean Mode
  - Sensor: Cycle Count
  - Sensor: Main Unit Status
  - Sensor: Robot Status
  - Sensor: Robot Type
  - Sensor: RSSI
  - Sensor: Network Name
  - Sensor: Status (Calculated Status)
  - Number: LED Intensity
- Support translation for
  - Vacuum: Fan Speed
  - Sensor: Filter Status
  - Sensor: Robot Status
  - Sensor: Main Unit Status
  - Sensor: Clean Mode
  - Sensor: Status
  - Select: LED Mode

## v0.3.4

- Fix error upon restart caused by attempt to handle message from AWS MQTT Broker during restart of HA
- Fix Cycle Time sensor to represent minutes of the current program
- Fix Cycle Time Left sensor to represent seconds left for the current program to be completed
- Remove debugging API
- Add diagnostics support (Settings -> Devices & Services -> MyDolphin Plus -> 3 dots menu -> Download diagnostics)
- Fix LED Mode select values

## v0.3.3

- Add AWS Broker disconnection recovery process
- Collect the Motor Unit Serial Number from API instead of try to calculate it

## v0.3.2

- Fix Filter Bag sensor
- Core fix: wrongfully reported logs of entities getting updated when no update perform
- Replaced `store debug data` switch and the feature of storing debug data to `/config/.storage` with debug API

**Endpoints**

| Endpoint Name                      | Method | Description                                                                                         |
| ---------------------------------- | ------ | --------------------------------------------------------------------------------------------------- |
| /api/mydolphin_plus/list           | GET    | List all the endpoints available (supporting multiple integrations), available once for integration |
| /api/mydolphin_plus/{ENTRY_ID}/api | GET    | JSON of all raw data from the MyDolphin Plus API, per integration                                   |
| /api/mydolphin_plus/{ENTRY_ID}/ws  | GET    | JSON of all raw data from the MyDolphin Plus WebSocket, per integration                             |

**Authentication: Requires long-living token from HA**

## v0.3.1

- Core alignment
- Constants cleanup
- Add retry mechanism for AWS token encryption process
- Fix get token API (API changed and new one requires encryption of data) [#76](https://github.com/sh00t2kill/dolphin-robot/issues/76)
- Add generate AWS token test file
- Store encrypted data within config file to avoid re-generating the file on every startup

## v0.3.0

- Fix deleting components when being removed, wrong parameter was sent to be deleted
- Update `core` to latest
- Separate API and WS to different classes
- Separate timers of update entities and data
- Update time remaining value

## v0.2.4

- IOT Class (`iot_class`) changed to `cloud_push`
- Removed time from cleaning mode select HA component (select, translations and services)
- Major refactor of HA Manager, Entity Manager and API (code cleanup)
- AWS IOT Broker works with asynchronous operations
- Publish all messages with QOS=1 (At least once)
- Add AWS Broker status binary sensor
- Override Time Left to 0 when robot is not cleaning
- Send explicit OFF command when toggling robot to off
- Vacuum state is being calculated from both states of head unit and the robot
- Add vacuum entity, replacing:
  - Cleaning mode select
  - Connection binary sensor
  - Power switch
  - All services
- Add locate to vacuum
- Major refactor to `Core`
  - all components are now part of the `Core`
  - Implementation should be done only in API, HA Manager and Configuration Manager
- Added `init` to vacuum state to show something is happening when a cycle is started
- Add {Robot Name} Store Debug Data switch - allows to set whether to store API and WebSocket the latest data for debugging
- Separate API / WS classes
- Separate timers for API / WS and Entities update

## v0.2.3

- Fix core issue while deleting entities

## v0.2.2

- Fix initialization order of API

## v0.2.1

- Fix cycle time left sensor - didn't take new vacuum states into account
- Fix storage API in case file doesn't exist
- Fix initialization order of API
- Removed unused files and code
- Core protect unsupported domains
- IOT Class (`iot_class`) changed to `cloud_push`

## v0.2.0

- Add vacuum start,stop,locate,pause service calls

  - `start` is equivalent to `turn_on` (ie start a cleaning cycle)
  - `stop` and `pause` are equivalent to `turn_off` (ie stop a cleaning cycle)
  - locate turns the LED on for 10 seconds and off again

- Major refactor to `Core`

  - all components are now part of the `Core`
  - Implementation should be done only in API, HA Manager and Configuration Manager

- Remapped vacuum status for each action - turn on, turn off, toggle, start, stop, pause

## v0.1.0

- Major refactor of HA Manager, Entity Manager and API (code cleanup)
- AWS IOT Broker works with asynchronous operations
- Publish all messages with QOS=1 (At least once)
- Add AWS Broker status binary sensor
- Override Time Left to 0 when robot is not cleaning
- Send explicit OFF command when toggling robot to off
- Vacuum state is being calculated from both states of head unit and the robot
- Add vacuum entity, replacing:
  - Cleaning mode select
  - Connection binary sensor
  - Power switch
  - All services

## v0.0.9

- Removed time from cleaning mode select HA component (select, translations and services)
- Moved the off_states of switch to constants

## v0.0.8

- Add a list of relevant states that also determine if a robot is not actively cleaning
- Added MyDolphin Plus to the standard HACS repo

## v0.0.7

- Cycle left time sensor: Add attribute of expected end time
- API: Add logs for server version, time and diff (compared to local time)
- API: change AWS connectivity request parameter of now, from UTC to local time
- API: Add connection validation on each step of the initialization process (for better debugging)

## v0.0.6

- Changed LED `switch` to `light` component

## v0.0.5

- Update the HA when `$aws/things/SERIAL/shadow/update/accepted` event received
- Fix `select` and `switch` state extraction
- Implement and test the following actions:
  - Power on / off
  - Led on / off
  - Lef mode
  - Cleaning mode

## v0.0.4

- HA is working with all components as READONLY (action not tested yet)

## v0.0.3

- Update todo in [README](README.md)
- Update `service.yaml`
- On load call topic `$aws/things/SERIAL/shadow/get` to load all details, this simulates loading the mobile app
- Add `get_accept.jsonc` file example file with all data being collected as part of `api.initialize` or `api.async_update` from MQTT
- Changed sensor `Connection Type` to binary_sensor of `Connection`
- Removed remote entity, instead exposed 2 additional services
  - `mydolphin_plus.drive` - Manually drive the robot
  - `mydolphin_plus.pickup` - Pickup
- Loading correct data for:
  - Binary Sensors: Status, Connection, Filter Bag Status, Delayed Schedule, Daily Schedule (Per day)
  - Select: Cleaning Mode, Led Mode
  - Sensor: Cleaning Time, Cleaning Time Left
  - Switch: Power, Led Enabled

## v0.0.2

- Create stub functions in MyDolphinPlusAPI and its proxy methods in MyDolphinPlusHomeAssistantManager
- Add HA components (More details in [README](README.md))
  - Binary Sensors: Status, Filter Bag Status, Delayed Schedule, Daily Schedule (Per day)
  - Remote
  - Select: Cleaning Mode, Led Mode
  - Sensor: Connection Type, Cleaning Time, Cleaning Time Left
  - Switch: Power, Led Enabled

## v0.0.1

Initial changes - functionality changes, refactor and restructuring of based code to match needs for HA custom component

Functionality:

- Add additional API call to retrieve robot details from `api/serialnumbers/getrobotdetailsbymusn`
- Subscribe to following MQTT topic to get all details from device
  - $aws/things/{}/shadow/get/#
  - $aws/things/{}/shadow/update/#
  - Maytronics/{}/main

Refactor / Restructure:

- Add boilerplate of HA custom component (based on Shinobi Video NVR)
- Add pre-commit
- Switch HTTP requests to async by changing all `requests` to `aiohttp`
- Cleanup string builders to more efficient approach
- Move constants to const file
- Move certificate `AmazonRootCA.pem` to API directory
- Use `logging` component for logging to console instead of `print`
- Update test file to call `MyDolphinPlusAPI` that will be used by HA
- Add testing environment variables

| Environment Variable | Type    | Default | Description                                                                                                               |
| -------------------- | ------- | ------- | ------------------------------------------------------------------------------------------------------------------------- |
| TEST_USERNANE        | String  | -       | Username used for MyDolphin Plus                                                                                          |
| TEST_PASSWORD        | String  | -       | Password used for MyDolphin Plus                                                                                          |
| DEBUG                | Boolean | False   | Setting to True will present DEBUG log level message while testing the code, False will set the minimum log level to INFO |

TODO:

- Create sensors and binary sensors based on data retrieved from the MyDolphin Plus app and cloud
- Test the solution within HA
- Add custom component to HACS
- Update [README.md](README.md) (currently available in info.md)
