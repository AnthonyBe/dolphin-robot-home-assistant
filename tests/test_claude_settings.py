"""Keep the list of commands that Claude Code may run without asking short."""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS = Path(__file__).parents[1] / ".claude" / "settings.json"
# Claude Code normally runs git commands that only read without asking, so git needs
# no rules.
# `gh api` isn't here because it can also write. The python rule still lets a script
# run anything, git and gh included
APPROVED = {
    "Bash(find:*)",
    "Bash(gh issue list:*)",
    "Bash(gh issue view:*)",
    "Bash(gh pr checks:*)",
    "Bash(gh pr diff:*)",
    "Bash(gh pr list:*)",
    "Bash(gh pr view:*)",
    "Bash(gh release list:*)",
    "Bash(gh release view:*)",
    "Bash(gh run list:*)",
    "Bash(gh run view:*)",
    "Bash(python:*)",
    "Read(*)",
}


def test_only_agreed_commands_run_without_asking() -> None:
    """A rule that covers more, such as every git command, has to be agreed first."""
    settings = json.loads(SETTINGS.read_text("utf-8"))

    assert set(settings["permissions"]["allow"]) <= APPROVED
    # These could skip the questions whatever the rules say
    assert "defaultMode" not in settings["permissions"]
    assert set(settings) == {"permissions"}, "agree hooks and other settings first"
