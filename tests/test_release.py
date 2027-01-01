"""Tests for the version check and notes that the Release workflow uses."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts import check, release

REPOSITORY = check.ROOT
WORKFLOW = REPOSITORY / ".github" / "workflows" / "release.yml"
CHANGELOG = """# Changelog

## {version}

### Fixed

- A long entry that
  goes on, with
  a third line.
- Another entry
  - A nested one
    that wraps.

A paragraph that
wraps too.

1. First
2. Second

## 2.2.0

- An older entry
"""


@pytest.fixture(autouse=True)
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Use a project in a temporary folder."""
    monkeypatch.setattr(check, "ROOT", tmp_path)
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release.sys, "argv", ["release", str(tmp_path / "notes.md")])
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    (tmp_path / check.PACKAGE).mkdir(parents=True)
    return tmp_path


def _write(project: Path, version: str, changelog: str = CHANGELOG) -> None:
    (project / check.PACKAGE / "manifest.json").write_text(
        f'{{"version": "{version}"}}'
    )
    (project / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    (project / "CHANGELOG.md").write_text(changelog.replace("{version}", version))


def test_normal_release(project: Path) -> None:
    _write(project, "2.3.0")

    assert release.main() == 0

    assert (project / "output").read_text() == "version=2.3.0\nprerelease=false\n"
    assert (project / "notes.md").read_text() == (
        "### Fixed\n\n"
        "- A long entry that goes on, with a third line.\n"
        "- Another entry\n"
        "  - A nested one that wraps.\n\n"
        "A paragraph that wraps too.\n\n"
        "1. First\n2. Second\n"
    )


def test_beta_is_a_prerelease(project: Path) -> None:
    _write(project, "2.3.0b10")

    assert release.main() == 0

    assert (project / "output").read_text() == "version=2.3.0b10\nprerelease=true\n"
    assert (project / "notes.md").read_text().startswith("This is a beta")


@pytest.mark.parametrize(
    "version",
    ["v2.3.0", "2.3", "2.3.0-beta1", "2.3.0b", "2.3.0b0", "2.3.0rc1", "02.3.0", "x"],
)
def test_other_formats_are_refused(project: Path, version: str) -> None:
    """Home Assistant doesn't see 2.3.0b2 as newer than 2.3.0-beta1."""
    _write(project, version)

    assert not check.check_versions()[0]
    assert release.main() == 1
    assert not (project / "output").exists()


@pytest.mark.parametrize(
    ("changelog", "reason"),
    [
        ("## Unreleased\n\n- New\n\n## {version}\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n- New\n\n## Unreleased\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n- New\n\n## [Unreleased]\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n- New\n\n## \\[Unreleased\\]\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n## 2.2.0\n\n- Old\n", "nothing about"),
        ("## {version}\n\n### Fixed\n\n### Changed\n", "nothing about"),
        ("## {version}\n\n<!--\nTODO\n-->\n", "has a comment"),
        ("<!--\n## {version}\n\n- Draft\n\n## 2.2.0\n-->\n", "has a comment"),
        ("## {version}\n\n- New\n\n## 2 new modes\n\n- Old\n", "Use ###"),
        ("## {version}\n\n```md\n## 2.2.0\n```\n", "only have headings"),
        ("## {version}\n\n- New\n\n# Unreleased\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n- New\n\n ## Unreleased\n\n- Old\n", "Unreleased"),
        ("Unreleased\n---\n\n- New\n\n## {version}\n\n- Old\n", "Unreleased"),
        ("## {version}\n\n### Fixed\n\n- \n", "nothing about"),
        ("## {version}\n\n###\n", "nothing about"),
        ("## {version}\n\n- New\n\n## Breaking changes\n\n- Old\n", "Use ###"),
        ("## {version}\n\n- New\n\n## 2.3.0b1\n\n- Old\n", "one section"),
        ("## {version}\n\n- New\n\n## 2.3.0-beta1\n\n- Old\n", "one section"),
        ("## {version} - 2027-01-01\n\n- New\n", "2.3.0 - 2027-01-01"),
        ("## Notes\n\n## {version}\n\n- New\n", "heading in"),
        ("## 2.2.0\n\n- Old\n", "CHANGELOG.md 2.2.0"),
        ("# Changelog\n", "CHANGELOG.md none"),
    ],
)
def test_unusable_changelog_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str], changelog: str, reason: str
) -> None:
    _write(project, "2.3.0", changelog)

    assert release.main() == 1
    assert reason in capsys.readouterr().out
    assert not (project / "output").exists()


@pytest.mark.parametrize(
    "line",
    [
        "```",
        "  ~~~",
        "> quote",
        "| a | b |",
        "<details>",
        "[a]: https://a",
        "===",
        "---",
        "# Title",
        " ### Title",
        "forced  ",
        "forced\\",
    ],
)
def test_other_markdown_is_refused(line: str) -> None:
    """Joining lines could break it, so say which line to change."""
    with pytest.raises(ValueError, match="only have headings"):
        release.join_lines(f"- New\n{line}\nmore")


def test_indented_code_is_refused() -> None:
    with pytest.raises(ValueError, match="only have headings"):
        release.join_lines("Text\n\n    code\n    more")


@pytest.mark.parametrize(
    "start", ["**bold**", "#16", "*x*", "-1", "`code`", "`<!--`", "[a](b)", "_x_"]
)
def test_wrapped_line_can_start_with_a_symbol(start: str) -> None:
    assert release.join_lines(f"- a\n  {start} b\n  c") == f"- a {start} b c"


def test_newest_changelog_section_can_be_published() -> None:
    """Shows a problem in the pull request instead of at the release."""
    changelog = (REPOSITORY / "CHANGELOG.md").read_text("utf-8")
    version, text, _ = release.newest_section(changelog)
    if version == "Unreleased":
        # As the release pull request will rename it
        version = "99.0.0"
        changelog = changelog.replace("## Unreleased", f"## {version}", 1)

    notes = release.release_notes(changelog, version)

    assert " ".join(text.split()) in " ".join(notes.split())


@pytest.mark.parametrize(
    ("version", "following", "allowed"),
    [
        ("2.3.0", "2.2.9", True),
        ("2.3.0b2", "2.2.0", True),
        ("2.3.0b2", "2.3.0b1", False),
        ("2.3.1", "2.3.0", True),
        ("2.3.1", "2.3.10", True),
        ("1.4.2", "v1.4.1", True),
        ("4.2.0-beta2", "4.1.4-beta1", True),
        ("4.2.0-beta2", "4.2.0-beta1", False),
        ("4.2.0", "4.2.0-beta1", False),
    ],
)
def test_section_before_must_be_another_version(
    version: str, following: str, allowed: bool
) -> None:
    changelog = f"## {version}\n\n- Use unreleased code\n\n## {following}\n\n- Old\n"

    if allowed:
        assert "- Use unreleased code" in release.release_notes(changelog, version)
    else:
        with pytest.raises(ValueError, match="one section"):
            release.release_notes(changelog, version)


def test_first_line_keeps_its_indentation() -> None:
    notes = release.release_notes("## 2.3.0\n\n  - a\n  - b\n", "2.3.0")

    assert notes == "  - a\n  - b\n"


def _steps() -> dict[str, dict]:
    workflow = yaml.safe_load(WORKFLOW.read_text("utf-8"))
    steps = workflow["jobs"]["release"]["steps"]
    return {step["name"]: step for step in steps if "name" in step}


@pytest.mark.parametrize(
    ("ref", "newest", "tags", "problem"),
    [
        ("main", "sha", "", None),
        ("other", "sha", "", "Run this on main"),
        ("main", "later", "", "Start a new run"),
        ("main", "", "", "Start a new run"),
        ("main", "sha", "2.3.0", "already tagged"),
    ],
)
@pytest.mark.parametrize("preview", [False, True])
def test_only_the_newest_untagged_commit_is_published(
    tmp_path: Path,
    ref: str,
    newest: str,
    tags: str,
    problem: str | None,
    preview: bool,
) -> None:
    """Run the workflow's own check, with a stand-in for git."""
    git = tmp_path / "git"
    git.write_text(
        "#!/bin/sh\n"
        'case "$3" in refs/heads/main) printf "$NEWEST\\t$3\\n";;\n'
        '"refs/tags/$TAGS") echo "sha $3";; esac\n'
    )
    git.chmod(0o755)

    result = subprocess.run(
        ["bash", "-e", "-c", _steps()["Check that it can be published"]["run"]],
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "NEWEST": newest,
            "TAGS": tags,
            "VERSION": "2.3.0",
            "PREVIEW": str(preview).lower(),
            "DEFAULT_BRANCH": "main",
            "GITHUB_REF": f"refs/heads/{ref}",
            "GITHUB_REF_NAME": ref,
            "GITHUB_SHA": "sha",
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == (1 if problem and not preview else 0), result
    assert (problem or "") in result.stdout
    assert bool(result.stdout) is bool(problem)


def test_preview_does_not_publish() -> None:
    step = _steps()["Publish"]

    assert step["if"] == "${{ !inputs.preview }}"
    assert '--target "$GITHUB_SHA"' in step["run"]
