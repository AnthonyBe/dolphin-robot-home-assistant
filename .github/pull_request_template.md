<!--
Title: `type: summary`, e.g. `fix: keep push updates after a reconnect`.
Types: feat, fix, refactor, perf, test, docs, ci, chore, release, revert.

Keep every heading; delete the comments. The
"PR description" check fails while a section is empty.
See CONTRIBUTING.md for the full standard.
-->

## Description

<!-- What was wrong or missing, what this does about it, and what the user will notice. -->

## Type of change

<!-- Tick at least one. -->

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor (no change in behaviour)
- [ ] Tests or CI
- [ ] Documentation
- [ ] Release

## Changes made

<!-- One bullet per change: name the file or function, what changed and why. -->

## Home Assistant quality scale and standards

<!--
Tick each item. If one doesn't apply, leave it unticked and add "N/A: reason"
to the end of it. Don't reword or delete items.
If no integration code changed, replace the whole list with: N/A: reason
-->

- [ ] Verified against the [Home Assistant developer docs](https://developers.home-assistant.io/), blog and [quality scale rules](https://contributors.home-assistant.io/core/quality-scale/), with no deprecated APIs
- [ ] Entities read state from the coordinator, and make no network calls to report it
- [ ] Sensors use native properties (`native_value`, `native_unit_of_measurement`)
- [ ] The web session comes from Home Assistant's helpers (no direct `aiohttp.ClientSession()`)
- [ ] Runtime state lives in `entry.runtime_data` (no `hass.data`)
- [ ] User-facing text and errors are translated
- [ ] Sensitive fields are redacted in diagnostics and never logged
- [ ] Unique IDs, entity IDs and stored config entry data are unchanged, or the break is described below

## Testing

<!-- Paste the real output of `uv run python scripts/check.py`, plus any live test on Home Assistant. Say what was NOT tested. -->

```text
```

## Breaking changes

<!-- Who is affected and what they must do, or "None". -->

## Related issues

<!--
`Closes #123`, `Part of #123`, or "None". If the fix also belongs upstream, link
the pull request on sebr/dolphin-robot-home-assistant or say why there isn't one.
-->

## Checklist

<!--
Tick each item once you have done it. If one doesn't apply, leave it unticked
and add "N/A: reason" to the end of it. Don't reword or delete items.
-->

- [ ] `CHANGELOG.md` is updated under Unreleased or the current beta, and the README and translations match the change
- [ ] I added tests that fail without this change
- [ ] New and existing tests pass locally, with no new warnings
- [ ] Code that is hard to understand has comments explaining why
- [ ] A new sub-agent that did not write the change reviewed it, and every finding is fixed or answered
- [ ] CodeRabbit reviewed the latest code, and every finding is fixed or answered
- [ ] Changes this depends on are merged and published
- [ ] No tokens, passwords or personal data in the code, tests or output above
