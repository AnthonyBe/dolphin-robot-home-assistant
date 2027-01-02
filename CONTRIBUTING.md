# Contributing

Thanks for helping improve MyDolphin Plus. Contributions are welcome as bug reports, documentation updates, translations, tests, and code changes.

## Before opening a pull request

- Check existing issues and pull requests to avoid duplicate work.
- Keep changes focused on one fix or feature at a time.
- Update `README.md`, `CHANGELOG.md`, or files in `docs/` when behavior or user-facing setup changes.
- For Home Assistant changes, follow the existing integration structure under `custom_components/mydolphin_plus/`.

## Development setup

The project uses [uv](https://docs.astral.sh/uv/) for Python 3.14 and its dependencies. A devcontainer (`.devcontainer.json`) sets everything up for VS Code; to work outside it, install uv and run `uv sync`.

| Command | What it does |
|---|---|
| `scripts/setup` | Installs system packages, uv and the dependencies (used by the devcontainer) |
| `scripts/develop` | Starts Home Assistant on port 8123 with the integration loaded and debug logging on |
| `scripts/lint` | Formats and lints with ruff, fixing what it can |
| `scripts/tests` | Runs the pytest suite |
| `uv run python scripts/check.py` | Runs the checks that work locally and prints a summary for the pull request |
| `scripts/version-bump` | Bumps the version in `manifest.json` and `pyproject.toml` |

Run `scripts/lint`, then `uv run python scripts/check.py`, before opening a pull request. Everything must say `PASS`. CI also runs hassfest, HACS validation, the pull request description check and the tests on the newest Home Assistant.

`.ruff.toml` turns on every ruff rule, then lists the ones the existing code still breaks. New code should pass them anyway. When you clean up a rule across the code, remove it from that list.

## The standard for each change

The goal is to meet every rule up to Platinum on Home Assistant's [integration quality scale](https://contributors.home-assistant.io/core/quality-scale/), apart from the two that `awsiotsdk` rules out (see the README). `custom_components/mydolphin_plus/quality_scale.yaml` shows where each rule stands. Update it when a change meets a rule, or stops meeting one.

1. **Branch** from `main`: `fix/...`, `feat/...`, `docs/...`, `ci/...`.
2. **Change one thing.** Unrelated fixes get their own pull request.
3. **Test it.** A fix needs a test that fails without it.
4. **Update `CHANGELOG.md`** under `## Unreleased`, or under the current beta's heading while a beta is out, written for users. Use only `###` headings, lists and plain text, as it becomes the release notes.
5. **Run the checks** and paste their real output into the pull request.
6. **Complete every section** of the pull request template. The title is `type: summary`, for example `fix: keep the login after an outage`.
7. **Get two reviews.** First, a new sub-agent that did not write the change (or another person). Then comment `@coderabbitai review`, and again after each round of fixes. Fix or answer every finding.
8. **Merge** with a merge commit once all checks pass. That keeps the history in step with the repository this one is forked from.

| Standard | Enforced by |
|---|---|
| Lint and formatting | `scripts/check.py`: ruff |
| Strict typing | `scripts/check.py`: `mypy` |
| Tests pass, and coverage doesn't drop below the minimum | `scripts/check.py`: pytest |
| No warnings from our code, and no deprecated or blocking use reported by Home Assistant | `pytest.ini`, `tests/conftest.py`, `tests/test_deprecations.py` |
| Home Assistant web session, `runtime_data`, native sensor properties, network access only in the managers | pytest: `tests/test_standards.py` |
| Same version in the manifest, `pyproject.toml` and changelog, in the format below | `scripts/check.py` |
| Works on the oldest supported and newest Home Assistant, betas included | CI: both test jobs, on every pull request and weekly |
| Valid manifest, translations and store metadata | CI: hassfest and HACS validation, which runs the Marketplace checks; `tests/test_marketplace.py` |
| Workflows with limited access, actions pinned to a commit, no values pasted into scripts, and no Git credentials kept | `scripts/check.py`: zizmor; pytest: `tests/test_workflows.py` |
| Complete pull request title and description | CI: `scripts/check_pr.py` |
| Everything CI can't prove | The template's checklists, and both reviews |

If a machine can check something, add it to a script or test as well as the checklist. Raise the coverage minimum in `scripts/check.py` as tests are added; never lower it, or skip a test, to make a check pass.

Don't change unique IDs, entity IDs, stored config entry data or the minimum Home Assistant version without agreeing it first.

## Pull request guidelines

- Explain the user-visible change and why it is needed.
- Include test details, even when the test is manual.
- Keep secrets, tokens, account emails, and robot identifiers out of issues, logs, and pull requests.
- Prefer small, reviewable pull requests over broad refactors.

## Security problems

Report these privately, as [SECURITY.md](SECURITY.md) explains, not in an issue or pull request.

## Keeping in step with upstream

This is a fork of [sebr/dolphin-robot-home-assistant](https://github.com/sebr/dolphin-robot-home-assistant). To let changes go back:

- Merge its `main` when it changes, in a pull request of its own.
- Keep each pull request to one change, so it can be offered upstream by itself. Branch from upstream's `main` and cherry-pick it.
- Leave these behind, as they only suit this fork: the links, code owner and version in `manifest.json`, the link in `consts.py`, the icon, the README's introduction, button and install steps, the issue form links, `tests/test_marketplace.py`, and the minimum Home Assistant and Python versions, as upstream still supports 2026.1.

## Creating a release

1. Run `scripts/version-bump` on a new branch and pick the bump. Versions look like `1.5.0` for normal releases and `1.5.0b1` for betas, like Home Assistant's own. Versions up to v1.4.1 began with a `v`.
2. Rename `## Unreleased` (or the beta's heading) in `CHANGELOG.md` to the new version, open a `release: X.Y.Z` pull request and merge it.
3. Run the **Release** workflow on `main` from the Actions tab. To see the version and notes first, run it with **Only show the version and notes**.

The workflow tags the newest commit on `main` with the version in `manifest.json`, and publishes that changelog section as the notes. It stops if the version is already published or tagged on other code, doesn't match the changelog, or there are changes under `## Unreleased`. If a run fails, start a new one instead of running it again. It also finishes a release that GitHub only tagged, as long as `main` hasn't changed. Don't create tags or releases by hand: the Marketplace goes by the tag and its pre-release setting, and doesn't warn you if they are wrong.

A ruleset for all tags blocks updates and deletions, so a published version can't change.

### Betas

Publish a beta first when a change needs a real robot to prove it: signing in, the connection, robot state or commands. Other changes can go straight to a normal release.

- Pick **beta** in `scripts/version-bump`. It numbers them `1.5.1b1`, `1.5.1b2` and so on, and **patch** then turns the last one into `1.5.1`. For a beta of a minor or major version, set it by hand in `manifest.json` and `pyproject.toml`, then run `uv lock`.
- Follow the steps above. The workflow marks the version as a pre-release by itself, so the Marketplace only offers it to people who include pre-releases.
- Use one changelog section for the whole version. While a beta is out, add new entries to that section and rename its heading for the next beta, and to `1.5.1` for the normal release.
- Try it on a robot through the Marketplace: start and stop a clean, use the manual control, and check the log and diagnostics. Say in the release pull request what was tried. Then publish the normal release.

## Contributors

Thanks to everyone who has contributed to this project:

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

If you contributed and are missing from this list, please open a pull request to add your name.
