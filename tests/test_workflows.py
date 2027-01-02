"""Keep the GitHub workflows safe to run."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).parents[1] / ".github" / "workflows").glob("*.y*ml"))
# Jobs that need more than read access
JOB_ACCESS = {("release.yml", "release"): {"contents": "write"}}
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
                # zizmor allows any job that asks to keep them
                assert keeps is False, name

    for step in steps:
        if uses := step.get("uses"):
            # A tag or branch can be moved to other code
            assert PINNED.fullmatch(uses), uses

        script = f"{step.get('run')}{step.get('with', {}).get('script')}"
        assert "${{" not in script, "pass values in through env"


HEAD = "a" * 40
OTHER = "b" * 40


@pytest.mark.parametrize(
    ("refs", "published", "problem"),
    [
        pytest.param({"heads/main": HEAD}, False, None, id="new version"),
        pytest.param(
            {"heads/main": HEAD, "tags/1.2.0": HEAD},
            False,
            None,
            id="GitHub failed after tagging",
        ),
        pytest.param(
            {"heads/main": HEAD, "tags/1.2.0": OTHER, "tags/1.2.0^{}": HEAD},
            False,
            None,
            id="tag with a message",
        ),
        pytest.param(
            {"heads/main": HEAD, "tags/1.2.0": HEAD},
            True,
            "already published",
            id="published",
        ),
        pytest.param(
            {"heads/main": HEAD, "tags/1.2.0": OTHER},
            False,
            "tagged on other code",
            id="tag on other code",
        ),
        pytest.param({"heads/main": OTHER}, False, "has changed", id="old run"),
    ],
)
@pytest.mark.parametrize("preview", ["false", "true"])
def test_release_only_publishes_once(
    tmp_path: Path,
    refs: dict[str, str],
    published: bool,  # noqa: FBT001
    problem: str | None,
    preview: str,
) -> None:
    """A new run finishes a release that GitHub only tagged, and nothing else."""
    result = check_release(tmp_path, refs, published=published, preview=preview)

    assert result.returncode == (1 if problem and preview == "false" else 0)
    assert (problem or "") in result.stdout
    assert bool(result.stdout) == bool(problem)


def test_release_stops_if_the_tags_cannot_be_read(tmp_path: Path) -> None:
    """Otherwise it could publish a tag that is on other code."""
    refs = {"heads/main": HEAD, "tags/fail": OTHER}

    assert check_release(tmp_path, refs).returncode not in (0, 1)


def check_release(
    tmp_path: Path,
    refs: dict[str, str],
    *,
    published: bool = False,
    preview: str = "false",
) -> subprocess.CompletedProcess[str]:
    """Run the workflow's check against a pretend GitHub with these refs."""
    workflow = yaml.safe_load(
        next(path for path in WORKFLOWS if path.name == "release.yml").read_text(
            "utf-8"
        )
    )
    script = next(
        step["run"]
        for step in workflow["jobs"]["release"]["steps"]
        if step.get("name") == "Check that it can be published"
    )
    # Stand-ins that answer like git ls-remote and gh release view
    remote = "".join(f"{sha}\trefs/{name}\n" for name, sha in refs.items())
    (tmp_path / "refs").write_text(remote)
    git = """#!/bin/bash
grep -q refs/tags/fail "$REFS" && [[ "$*" == *refs/tags/* ]] && exit 128
for ref in "${@:3}"; do
  awk -F '\\t' -v ref="$ref" '$2 == ref' "$REFS"
done
"""
    for name, text in {
        "git": git,
        "gh": f"#!/bin/bash\nexit {0 if published else 1}\n",
    }.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)

    return subprocess.run(  # noqa: S603
        ["/bin/bash", "-e", "-c", script],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "REFS": str(tmp_path / "refs"),
            "VERSION": "1.2.0",
            "PREVIEW": preview,
            "DEFAULT_BRANCH": "main",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_REF_NAME": "main",
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_SHA": HEAD,
        },
        capture_output=True,
        text=True,
        check=False,
    )
