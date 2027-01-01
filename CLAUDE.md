# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Commands

- **Setup**: `scripts/setup` - Install dependencies and set up development environment (devcontainer). Locally, `uv sync` is enough.
- **Lint**: `scripts/lint` - Format code with ruff and run linting checks
- **Test**: `scripts/tests` - Run pytest with verbose output
- **Development**: `scripts/develop` - Start Home Assistant in development mode with debug logging
- **All checks**: `uv run python scripts/check.py` - The checks that work locally, with a summary to paste into the pull request
- **Version bump**: `scripts/version-bump` - Bump the version in `manifest.json` and `pyproject.toml` before a release

## Rules for AI Agents

Follow `CONTRIBUTING.md` for every change. In addition:

- Never push to `main`, merge a pull request or publish a release. The maintainer does those
- Paste the real output of `scripts/check.py`. Never write or edit results by hand, and say plainly what was not tested
- Tick a checklist item only if you did it in this change
- Before asking for a merge, have a new sub-agent review the full diff. Give it the diff and `CONTRIBUTING.md`, not your own reasoning
- Comment `@coderabbitai review` when you open a pull request and after each round of fixes
- Check the current Home Assistant developer docs before using a Home Assistant API. Don't rely on memory

## Repository Architecture

This is a Home Assistant custom integration for Maytronics Dolphin pool cleaners that use the MyDolphin Plus app. The domain is `mydolphin_plus`.

### Core Structure

- `custom_components/mydolphin_plus/` - Main integration code
  - `__init__.py` - Entry point; stores the login tokens from the config flow, builds the `ConfigManager` and `MyDolphinPlusCoordinator`
  - `config_flow.py` - UI setup flow (delegates to `managers/flow_manager.py`)
  - `diagnostics.py` - Diagnostics download
  - Platform files: `binary_sensor.py`, `light.py`, `number.py`, `remote.py`, `select.py`, `sensor.py`, `vacuum.py`
  - `services.yaml`, `strings.json`, `translations/` - Services and UI strings

### Managers

- `managers/rest_api.py` - `RestAPI`: logs in to the Maytronics cloud (email OTP), refreshes tokens, and fetches robot details and AWS credentials
- `managers/aws_client.py` - `AWSClient`: MQTT connection to AWS IoT for live robot state and commands (uses `managers/AmazonRootCA.pem`)
- `managers/coordinator.py` - `MyDolphinPlusCoordinator`: owns the API and AWS clients, maps their data onto entity descriptions
- `managers/config_manager.py` - Config entry data, options and stored tokens and serial numbers

### Common and Models

- `common/` - Constants (`consts.py`), entity descriptions, `integration_info.py` (name and version from the manifest), enums for robot, power supply, clean mode and joystick state
- `models/` - Data classes; `system_details.py` turns the raw AWS shadow into the vacuum and calculated states

### Docs

- `docs/Maytronics/` - How the integration talks to Maytronics: overview, OTP setup, startup, ongoing calls and events, error recovery, entity actions. Start at `00-overview.md` and read the relevant file before changing the coordinator, API or AWS client
- `docs/MQTT_DEBOUNCING.md` - How MQTT updates are debounced
- `docs/ha-compat-last-audit.md` - Last Home Assistant forward-compatibility check (see the `ha-integration-forward-compat` skill)
- `docs/HA_ENTITIES.md` - Entities the integration creates

### Development Environment

- Home Assistant 2026.11.0 (the minimum in `hacs.json`; keep the two in step), Python 3.14, managed by `uv`
- Configuration in `config/configuration.yaml` with debug logging enabled for the `mydolphin_plus` component
- Custom component loaded via PYTHONPATH in `scripts/develop`

### Branches and Releases

- This is a fork of `sebr/dolphin-robot-home-assistant` (remote `upstream`), itself a fork of `sh00t2kill/dolphin-robot`. Work branches from `main` and PRs go back to `main`
- Keep the `fix/...` branches that have open pull requests on `sebr/dolphin-robot-home-assistant`; deleting one closes its pull request
- Meet the [Marketplace requirements](https://contributors.home-assistant.io/marketplace/) (formerly HACS). Say Marketplace, except in the names of HACS tools and files. Wrap the parts of the README that only suit GitHub in `ha-marketplace:exclude` markers
- Versions in `manifest.json` look like `v1.0.26` or `v1.0.26b3`; `scripts/version-bump` and the Release workflow expect that form

### Testing

Tests live in `tests/` and use pytest with `pytest-homeassistant`, whose version sets the Home Assistant version; keep it in step with `homeassistant` in `pyproject.toml`. CI also runs them on the newest Home Assistant. Only `test_*.py` files run. `tests/api_test.py`, `tests/genereate_aws_token_test.py` and `tests/translation_compare.py` are manual scripts that need live credentials or extra packages; pytest and ruff skip them. `.ruff.toml` also relaxes rules for the test files that came from upstream.

### Code Standards

- ruff with the `ALL` rule set (target Python 3.14); run `scripts/lint` before committing
- `.ruff.toml` lists rules the inherited code still breaks under `per-file-ignores` for `custom_components/**`. New code should pass them anyway; remove a rule from that list once the code is clean
- Type hints on all new code. mypy is strict, except in the modules that `pyproject.toml` lists; remove a module from that list once it passes
- Follow Home Assistant integration patterns; see the `home-assistant-integration-knowledge` skill. Upstream keeps its own skills in `.cursor/skills/`; `.claude/skills/` links to them
