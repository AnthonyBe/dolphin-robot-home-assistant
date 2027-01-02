<!-- markdownlint-disable no-inline-html -->
# MyDolphin Plus for Home Assistant

<!-- ha-marketplace:exclude-start -->
[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=AnthonyBe&repository=dolphin-robot-home-assistant&category=integration)
[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=mydolphin_plus)

[![Validate](https://github.com/AnthonyBe/dolphin-robot-home-assistant/actions/workflows/validate.yml/badge.svg)](https://github.com/AnthonyBe/dolphin-robot-home-assistant/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

Monitor and control a Maytronics Dolphin pool robot from [Home Assistant](https://www.home-assistant.io/), for robots that use the MyDolphin Plus app.

This is a fork of [sebr/dolphin-robot-home-assistant](https://github.com/sebr/dolphin-robot-home-assistant), itself a fork of [sh00t2kill/dolphin-robot](https://github.com/sh00t2kill/dolphin-robot), the version listed in the Marketplace. It adds fixes and features that haven't reached them yet. If you use one of those now, see [Switching from Another Version](#switching-from-another-version).

<a href="https://www.buymeacoffee.com/AnthonyBe" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/default-orange.png" alt="Buy Me A Coffee" height="28" width="119"></a>

## Supported Devices

This integration works with Dolphin robots that:

- use the [MyDolphin Plus app](https://www.maytronics.com/), and
- connect to the cloud through the power supply's Wi-Fi ("Always Connected").

It talks to the same Maytronics cloud as the app, so it needs a MyDolphin Plus account with the robot already paired.

The following robots have been tested with this fork. As an unofficial project that Maytronics doesn't support, it can't promise to keep working with current or future robots.

- Dolphin Premium 2000 (robot type S4)
- Dolphin Aquawize AW6 (robot type Q7)

M700 robots also get a water temperature sensor.

## Supported Entities

Home Assistant creates two devices: the **robot**, and its **power supply**, which holds the Wi-Fi and cloud connection.

- `vacuum` to start, pause, stop and pick up the robot, and to choose its clean mode.
- `number` for the current clean's cycle time and the LED brightness.
- `sensor` for status, clean mode, cycle time left, filter bag, cycle count, errors, Wi-Fi signal and network name, and water temperature on M700 robots.
- `binary_sensor` for the cloud connection and the power supply connection.
- `button` to reset the filter bag indicator.
- `light` and `select` to turn the robot's LED on and off and choose its mode.
- `remote` to drive the robot by hand.

## Installation

<!-- ha-marketplace:exclude-start -->
### Install from the Marketplace

You need Home Assistant 2026.11 or newer.

1. Go to **Settings > Marketplace**.
2. Use the **Open in the Marketplace** button above, or choose **Add from link** and enter `https://github.com/AnthonyBe/dolphin-robot-home-assistant`.
3. Install **MyDolphin Plus** and restart Home Assistant.

On an older Home Assistant, update it first. [v1.3.1](https://github.com/AnthonyBe/dolphin-robot-home-assistant/releases/tag/v1.3.1) is the last version that works from 2026.1.

To install by hand instead, download the [latest release](https://github.com/AnthonyBe/dolphin-robot-home-assistant/releases/latest), copy `custom_components/mydolphin_plus` into your Home Assistant `config/custom_components` folder, and restart.
<!-- ha-marketplace:exclude-end -->

### Betas

Some versions are published as a beta first, such as 1.5.0b1, to try them on real robots. You only get them if you ask for them:

1. Back up Home Assistant.
2. Open **MyDolphin Plus** in the Marketplace and select **Include pre-releases** in the ⋮ menu. The beta then shows up under **Settings > Updates**, but only while it is newer than the latest normal release.
3. Install it and restart Home Assistant.

Connect your GitHub account in the Marketplace too, if you haven't. Without it, Home Assistant doesn't check for later versions of an integration added from a link, so you would stay on the beta. It checks every 48 hours and when it starts.

<!-- ha-marketplace:exclude-start -->
If you copied the files in by hand, Home Assistant shows no updates. Download the beta from the [releases](https://github.com/AnthonyBe/dolphin-robot-home-assistant/releases) and replace the files instead.
<!-- ha-marketplace:exclude-end -->

The normal release that follows then replaces the beta. To leave earlier, clear **Include pre-releases** and restore the backup, which also undoes your other changes since then. Please report problems as an [issue](https://github.com/AnthonyBe/dolphin-robot-home-assistant/issues), with the version and the diagnostics.

### Set up in Home Assistant

1. Go to **Settings > Devices & Services**.
2. Click **+ Add Integration**.
3. Search for `MyDolphin Plus`.
4. Enter the email address of your MyDolphin Plus account.
5. Maytronics emails you a one-time login code. Enter it in Home Assistant.

The integration then keeps itself logged in. You only need a new code if Maytronics ends the login, which can happen after about 30 days, or if you remove and re-add the integration. Home Assistant asks you to sign in again when that happens.

### Help

Common set-up mistakes:

- Installing the integration and stopping there. You still need to add it in **Devices & Services**.
- Not restarting Home Assistant after installing.
- Using an email that the MyDolphin Plus app doesn't know. Check that you can sign in to the app with it first.

### Switching from Another Version

The versions from `sebr` and `sh00t2kill` use the same `mydolphin_plus` domain, so only one can be installed. Back up Home Assistant first.

**In the Marketplace**, you set the robot up again, because it won't uninstall an integration that is still set up:

1. Check that you can read the email of your MyDolphin Plus account. You need a new login code.
2. Open the version you have, choose **Delete and uninstall**, and restart Home Assistant. This deletes the MyDolphin Plus setup with its devices and entities.
3. Install this version, restart again, and set up MyDolphin Plus.

Home Assistant keeps removed devices and entities for 30 days and restores them when you add the same robot, so entity IDs, areas, names and history should carry over. While you switch, keep Home Assistant in the same language and don't rename the robot in the MyDolphin Plus app, because unique IDs are built from those names. Don't change any names or areas in the last step of the setup, as that can change entity IDs. Set them later from the device's page. Afterwards, check your automations and dashboards.

**If you copied the files in by hand**, replace them with this version's and restart. Your setup stays.

## What to Expect

These look like faults, but they are how the robot and the Maytronics cloud work. They were seen on a Dolphin Aquawize AW6, so other models may differ.

### Starting and stopping

- **Changes take a few seconds to show.** Commands and updates go through the Maytronics cloud. In our tests, Start took about 3 seconds to show and Stop about 5. The Vacuum Card offers Stop once the robot shows as Cleaning.
- **Choosing a clean mode starts a clean.** Home Assistant calls the mode the vacuum's fan speed. The robot has one command for both. While it is idle, choosing a different mode is enough, so don't press Start as well. Choosing the mode that is already selected does nothing; press Start for that.
- **Pause and Stop both show as Docked, not Paused.** Either one turns the robot off at its power supply, which ends the clean. Start begins a new clean with the full time, not the rest of the old one, and the cycle count goes up.
- **Docked usually means idle.** It doesn't say where the robot is in the pool.
- **Turning the power supply back on can start a clean.** If a smart plug or timer cuts its power, the robot may start cleaning when the power returns, whatever its schedule says.

### Manual control

- **Manual Control turns itself off after 10 seconds without a command.** The robot leaves manual mode by itself, and its light changes from green to blue.
- **Cleaning takes another 10 seconds or so to start again** after manual mode ends, whether you turned it off or it timed out.

### Sensors

- **Filter Status starts again with each clean.** It reads Not available for about the first 3 minutes, then Empty, and rises as the filter fills. A clean shorter than that ends without a reading.
- **Robot Status reads Disconnected between cleans.** The power supply turns the robot off when it isn't cleaning. The Power Supply Connection sensor shows whether the power supply is online.
- **Status reads Idle (Weekly) between cleans** when the robot has a weekly schedule in the MyDolphin Plus app.

### Connection

- **The robot keeps cleaning while it is offline.** Its schedule runs in the power supply, so a lost Wi-Fi connection doesn't stop it. Home Assistant shows its entities as unavailable until it reconnects, apart from the two connection sensors. In automations, use `not_from: unavailable` if coming back shouldn't count as a change.
- **Home Assistant loses its own connection now and then**, often for a minute or so and sometimes for 10. The **AWS Broker** sensor shows it, and it reconnects by itself. The other entities keep their last state for 5 minutes, then become unavailable. Commands show an error in those first 5 minutes. After that, Home Assistant skips them without an error, as it does for any unavailable entity. If an automation has to know, check the robot first:

  ```yaml
  - condition: not
    conditions:
      - condition: state
        entity_id: vacuum.{robot_name}
        state: unavailable
  ```

- **Reloading soon after a restart logs a warning** that the token fetch is rate limited. The integration tries anyway and normally connects.

## Vacuum Entity

The robot's **vacuum** entity starts and ends a clean. Pause and Stop do the same thing. **Return to base** runs Pickup, which brings the robot to the pool wall so you can lift it out.

### Clean Modes

The vacuum's fan speed is the clean mode. The list holds the modes your robot supports, as the MyDolphin Plus app shows them, plus Pickup. The integration reads them from Maytronics at startup. If it can't, it lists every mode.

Choosing a different mode starts a clean in that mode, and Pickup brings the robot to the pool wall. See [What to Expect](#what-to-expect).

| Mode     | App name      |
| -------- | ------------- |
| `all`    | Regular       |
| `short`  | Fast mode     |
| `floor`  | Floor only    |
| `water`  | Water line    |
| `ultra`  | Ultra clean   |
| `stairs` | Full coverage |
| `pickup` | Pickup        |

## Number Entities

### Cycle Time

A **cycle time** `number` entity shows how long the current clean runs, in minutes (1 to 600). Set it while the robot cleans to make the clean longer or shorter. The robot ignores it while idle, so Home Assistant shows an error instead.

When you start a clean from Home Assistant, the robot runs for its usual time for that mode, as set in the app.

### LED Intensity

An **LED intensity** `number` entity sets the brightness of the robot's LED, from 0 to 100%.

## Sensor Entities

### Status

A **status** `sensor` shows the overall state of the robot and power supply: Off, On, Checking Environment, Cleaning, Programming, Idle (Delay), Idle (Weekly) or Error. Its attributes hold the robot and power supply states it's based on.

### Robot Status and Power Supply Status

A **robot status** `sensor` and a **power supply status** `sensor` show what each part reports on its own.

### Clean Mode

A **clean mode** `sensor` shows the mode of the current or last clean.

### Cycle Time Left

A **cycle time left** `sensor` shows how long the current clean has left. Home Assistant shows it in hours and minutes, and you can choose another unit in the entity settings.

### Filter Status

A **filter status** `sensor` shows how full the filter bag is: Empty, Partially full, Getting full, Almost full or Full. Use the **Reset Filter Indicator** button once you've cleaned it.

### Cycle Count

A **cycle count** `sensor` counts the cleans the robot has run.

### Robot Error and Power Supply Error

A **robot error** `sensor` and a **power supply error** `sensor` show the error from the current clean, or OK. See [Error Event](#error-event) for the codes.

### Wi-Fi

The power supply has an **RSSI** `sensor` for Wi-Fi signal strength, and a **network name** `sensor` for the network it's on.

### Temperature

M700 robots get a **temperature** `sensor` for the water temperature, in °C.

## Binary Sensor Entities

### AWS Broker

An **AWS broker** `binary_sensor` turns on while Home Assistant is connected to the Maytronics cloud.

### Power Supply Connection

A **power supply connection** `binary_sensor` turns on while the power supply is online.

## Button Entities

### Reset Filter Indicator

A **reset filter indicator** `button` clears the filter bag indicator after you clean the filter. The Filter Status sensor updates when the robot next reports.

## Light and Select Entities

### LED

An **LED** `light` turns the robot's LED on and off, and an **LED mode** `select` chooses its pattern: Blinking, Always on or Disco.

## Remote Entities

### Manual Drive

A **manual control** `remote` drives the robot by hand. It only works while the robot is running, so start a clean with the vacuum first. Turn it on to start manual mode, choose an activity to move, and turn it off to leave manual mode. Its state is `on` during manual mode.

The robot leaves manual mode by itself 10 seconds after the last command, even while it is moving, and the state goes back to `off`. To keep driving, send the direction again within 10 seconds.

Activities: `stop`, `forward`, `backward`, `left`, `right`.

```yaml
# Start manual mode and drive forward
service: remote.turn_on
target:
  entity_id: remote.{robot_name}_manual_control
data:
  activity: forward

# Stop and leave manual mode
service: remote.turn_off
target:
  entity_id: remote.{robot_name}_manual_control
```

Home Assistant builds the entity ID from the name, so it differs in other languages. If you added the robot before v1.3.0, it is still `remote.{robot_name}`.

## Error Event

The integration fires a `mydolphin_plus_error` event when the robot or power supply reports an error.

```json
{
  "name": "{Robot | Power Supply} Error",
  "Robot Name": "{Robot Name}",
  "state": 1,
  "Description": "{Robot | Power Supply} Error",
  "instructions": "steps to clear the fault, when known"
}
```

| Code | Description                   | Code | Description               |
| ---- | ----------------------------- | ---- | ------------------------- |
| 0    | OK                            | 13   | Wall/floor sensor 2       |
| 1    | DC in voltage                 | 14   | Robot stuck               |
| 2    | Out of water                  | 15   | Power supply overheat     |
| 3    | Impeller overload<sup>†</sup> | 16   | Power supply overload     |
| 4    | Impeller 1 underload          | 17   | Impeller 1 driver failure |
| 5    | Impeller overload<sup>†</sup> | 18   | Impeller 2 driver failure |
| 6    | Impeller 2 underload          | 19   | Drive 1 driver failure    |
| 7    | Drive overload<sup>†</sup>    | 20   | Drive 2 driver failure    |
| 8    | Drive 1 underload             | 21   | Servo overload            |
| 9    | Drive overload<sup>†</sup>    | 22   | Impeller 1 motor failure  |
| 10   | Drive 2 underload             | 23   | Impeller 2 motor failure  |
| 11   | Wall/floor sensor             | 24   | Drive 1 motor failure     |
| 12   | DC in voltage 23V             | 25   | Drive 2 motor failure     |
|      |                               | 255  | OK                        |

<sup>†</sup> The event's `instructions` field gives steps to clear the fault.

## Dashboard Cards

### Tile Card

The built-in tile card works well with the vacuum:

```yaml
type: tile
entity: vacuum.{robot_name}
show_entity_picture: true
features:
  - type: vacuum-commands
    commands:
      - start_pause
      - return_home
```

### Vacuum Card

[Vacuum Card](https://github.com/denysdovhan/vacuum-card) by Denys Dovhan shows the robot, its clean and its controls in one card. Install it from the Home Assistant Marketplace, then add a manual card. Replace `{robot_name}` with your robot's name, and check the entity IDs against your own.

```yaml
type: custom:vacuum-card
entity: vacuum.{robot_name}
image: /local/robot_icon_c.svg
stats:
  default:
    - entity_id: sensor.{robot_name}_filter_status
      value_template: "{{ value | replace('_', ' ') | capitalize }}"
      subtitle: Filter
    - entity_id: sensor.{robot_name}_cycle_count
      subtitle: Cleans
  cleaning:
    - entity_id: sensor.{robot_name}_clean_mode
      value_template: >-
        {{ {'all': 'Regular', 'short': 'Fast mode', 'floor': 'Floor only',
            'water': 'Water line', 'ultra': 'Ultra clean',
            'stairs': 'Full coverage', 'pickup': 'Pickup'}.get(value, value) }}
      subtitle: Mode
    - entity_id: sensor.{robot_name}_cycle_time_left
      value_template: "{{ (value | float(0) * 60) | round }}"
      unit: min
      subtitle: Time left
    - entity_id: sensor.{robot_name}_filter_status
      value_template: "{{ value | replace('_', ' ') | capitalize }}"
      subtitle: Filter
```

The time left template expects hours, which is what the sensor uses unless you chose another unit for it.

The card shows the same buttons for every vacuum. With a Dolphin robot:

| Button | What it does |
| --- | --- |
| Start | Starts a clean in the last mode used. If that was Pickup, choose a mode instead |
| Pause, Stop | Both end the clean. The robot can't resume one |
| Dock | Runs Pickup, which brings the robot to the pool wall |
| Continue | Shows during Pickup, and sends Pickup again |
| Locate | Shows an error, as the robot has no way to signal where it is |
| Fan speed menu | Starts a clean in the mode you choose, or runs Pickup. Choosing the current mode does nothing |

### Robot Picture

Copy the icons from [`www`](www) into your Home Assistant `config/www` folder. If you had to create that folder, restart Home Assistant. The Vacuum Card example uses one of the icons.

## Troubleshooting

### Logs and diagnostics

Before opening an issue, turn on debug logs:

```yaml
logger:
  default: warning
  logs:
    custom_components.mydolphin_plus: debug
```

Then attach the logs and the integration's diagnostics: **Settings > Devices & Services > MyDolphin Plus > ⋮ > Download diagnostics**. Both hide your email address, tokens, AWS keys, the robot's serial numbers and your Wi-Fi network name. Check a log before you post it all the same: error messages from Maytronics are mostly logged as they arrive, other integrations write to the same log, and logs from v1.4.0 and older can show the serial numbers, and logs and diagnostics from 1.4.2b1 and older can show the network name.

### Login code problems

- **No email arrives**: check spam, then try again. After several tries Maytronics may hold back codes for a few minutes.
- **"Invalid or expired login code"**: codes only last a short time. Start again to get a new one.
- **"Failed to send login code"**: Maytronics doesn't know the email. Check that you can sign in to the MyDolphin Plus app with it.

### Robot offline

If the power supply loses its connection for 24 hours, a repair appears in **Settings > Repairs** with steps to fix it. The robot may still be cleaning on its own schedule. The repair clears itself once the robot is back online; ignore it if you've put the robot away.

### Signed out

If Maytronics ends the login, Home Assistant asks you to sign in again with a new code. If it doesn't ask, or you can't finish, remove the integration and add it again.

Short internet or DNS outages don't sign you out. The integration reconnects once the network is back.

### Upgrading from 1.0.25b5 or older

Maytronics retired the old email and password login. After you update, Home Assistant asks you to sign in again with a login code. You don't need to reinstall.

## Quality

This integration aims for **Platinum**, the highest tier of Home Assistant's [integration quality scale](https://contributors.home-assistant.io/core/quality-scale/). It isn't there yet, and [two rules can't be met](#what-cant-be-met-and-why) for now. Custom integrations aren't given an official tier, so this is our own assessment.

[`quality_scale.yaml`](https://github.com/AnthonyBe/dolphin-robot-home-assistant/blob/main/custom_components/mydolphin_plus/quality_scale.yaml) lists every rule as done, still to do, or not applicable, with the reason for any that aren't done.

### What can't be met, and why

Two rules can't be met as long as the integration uses `awsiotsdk`, Amazon's own library for the service that Maytronics uses to talk to the robot. One of them is a Bronze rule, and each tier also needs every rule of the tiers below it. So by the official rules the integration can't reach any tier, not even Bronze, until that library changes or is replaced. We still aim to meet every other rule, up to Platinum.

| Rule | Why not |
| --- | --- |
| `async-dependency` (Platinum) | The library runs its own threads instead of using Home Assistant's event loop. It supports asyncio for web requests, but not for the messages that control the robot |
| `dependency-transparency` (Bronze) | A library has to be published from a public build system. Amazon builds and publishes this one on its own. The source code is public, and it has an open-source licence |

Replacing it would mean rewriting the part that controls the robot, with a risk of new faults and little that you would notice. There is no plan for that now.

Home Assistant doesn't [suggest Marketplace integrations](https://contributors.home-assistant.io/blog/2026/12/01/new-integrations-go-to-the-marketplace/) for devices it finds on your network, as it does for the ones it ships. This integration doesn't discover the power supply yet either. That could be added, so `discovery` can be met, but it would only work once the integration is installed.

The rules about entity names and unique IDs (`has-entity-name`, `entity-unique-id` and `entity-translations`) can be met, but aren't yet. The IDs are built from the robot's name and the language, so changing them needs a migration that keeps your entity IDs, history and automations.

## Contributors

Thanks to everyone who has worked on this integration, upstream and here:

- [Elad Bar](https://github.com/elad-bar)
- Dan Wheaton
- [sh00t2kill](https://github.com/sh00t2kill)
- [tigers75](https://github.com/tigers75)
- [Loïc](https://github.com/zoic21)
- Gil Peeters
- [devilismyfriend](https://github.com/devilismyfriend)
- [yumlevi](https://github.com/yumlevi)
- [grillp](https://github.com/grillp)
- [lordlala](https://github.com/lordlala)

See [Contributing](CONTRIBUTING.md) to help out. For every entity and attribute, see [docs/HA_ENTITIES.md](docs/HA_ENTITIES.md).
