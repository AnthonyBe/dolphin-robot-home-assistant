# MQTT Update Debouncing

The robot reports over MQTT, often with several messages at once. The integration groups them, so a burst makes one update of the entities instead of one per message.

All of this is in `managers/coordinator.py`.

## What Updates the Entities

| Source           | When                                         | How                                                                            |
| ---------------- | -------------------------------------------- | ------------------------------------------------------------------------------ |
| MQTT message     | Within 1 second of the first message         | `_on_mqtt_data_update()` starts the debouncer, unless it is already waiting    |
| MQTT message     | At once, if the last refresh was 5+ seconds ago | `_on_mqtt_data_update()` skips the debouncer                                |
| Manual mode ends | 10 seconds after the last joystick command   | `_async_end_manual_mode()` in `managers/aws_client.py`, treated like a message |
| Command          | At once                                      | `async_execute_device_action()` in `common/base_entity.py`                     |
| Scheduled update | Every 30 seconds                             | `update_interval`; it also asks the robot for its full state                   |

All but the last call `async_request_refresh()`, which has a cooldown of its own.

## The Two Waits

| Setting                    | Value    | Effect                                                                                           |
| -------------------------- | -------- | ------------------------------------------------------------------------------------------------ |
| `_mqtt_debouncer` cooldown | 1 second | Runs 1 second after the first message of a burst. Later messages join it and don't restart it    |
| `REFRESH_COOLDOWN_SECONDS` | 1 second | The least time between requested refreshes. The first runs at once and later ones wait for the end |

Together, a message shows in at most about 2 seconds.

Home Assistant's default for the second wait is 10 seconds. That delayed the answer to every command: the command refreshed at once, before the robot had reacted, and the robot's report then waited out the 10 seconds.

## What a Refresh Costs

A refresh works out the entities' states from messages that have already arrived. It doesn't contact Maytronics more often, because these keep their own intervals:

- the request for the robot's full state, every 30 seconds (`UPDATE_WS_INTERVAL`)
- the REST update, every hour (`UPDATE_API_INTERVAL`)

If a robot sent messages without a break, the entities would update about once a second. A Dolphin Aquawize AW6 doesn't: while cleaning, it causes about two updates every 30 seconds.

## Example: Pause

```mermaid
sequenceDiagram
    participant HA as Home Assistant
    participant Coord as Coordinator
    participant Robot

    HA->>Robot: Pause
    HA->>Coord: async_request_refresh()
    Coord->>HA: Refresh at once, still cleaning
    Robot->>Coord: Report: power supply off
    Note over Coord: Up to 1 second in the MQTT debouncer
    Note over Coord: Up to 1 second of refresh cooldown
    Coord->>HA: Refresh, docked
```

## Tests

`tests/test_refresh.py` covers a report after a command and a burst of 30 messages.
