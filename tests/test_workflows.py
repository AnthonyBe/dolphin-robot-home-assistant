"""Keep the GitHub workflows safe to run."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).parents[1] / ".github" / "workflows").glob("*.y*ml"))
# Jobs that need more than read access
JOB_ACCESS = {("release.yml", "release"): {"contents": "write"}}
# Jobs that push with the checkout's credentials. zizmor allows any job that asks
KEEPS_CREDENTIALS = {("release.yml", "release")}
PINNED = re.compile(r"[\w.-]+(/[\w.-]+)+@[0-9a-f]{40}")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_workflow_is_hardened(path: Path) -> None:
    """Access is limited, actions are pinned and no input becomes part of a script."""
    workflow = yaml.safe_load(path.read_text("utf-8"))
    steps = [step for job in workflow["jobs"].values() for step in job["steps"]]

    assert workflow["permissions"] in ({}, {"contents": "read"})

    # A job's own permissions replace the workflow's
    for name, job in workflow["jobs"].items():
        assert job.get("permissions") == JOB_ACCESS.get((path.name, name)), name

        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout@"):
                keeps = step.get("with", {}).get("persist-credentials", True)
                assert keeps is ((path.name, name) in KEEPS_CREDENTIALS), name

    for step in steps:
        if uses := step.get("uses"):
            # A tag or branch can be moved to other code
            assert PINNED.fullmatch(uses), uses

        script = f"{step.get('run')}{step.get('with', {}).get('script')}"
        assert "${{" not in script, "pass values in through env"
