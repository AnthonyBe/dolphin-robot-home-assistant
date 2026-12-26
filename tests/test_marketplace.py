"""Checks for what the Marketplace needs, beyond the validators CI runs."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
from awesomeversion import AwesomeVersion

ROOT = Path(__file__).parent.parent
INTEGRATION = ROOT / "custom_components" / "mydolphin_plus"
REPOSITORY = "https://github.com/AnthonyBe/dolphin-robot-home-assistant"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(name="manifest")
def manifest_fixture() -> dict:
    """Return the integration's manifest."""
    return json.loads((INTEGRATION / "manifest.json").read_text())


def test_manifest_points_at_this_repository(manifest: dict) -> None:
    """Help links and bug reports must reach whoever maintains this version."""
    assert manifest["documentation"] == REPOSITORY
    assert manifest["issue_tracker"] == f"{REPOSITORY}/issues"
    assert manifest["codeowners"] == ["@AnthonyBe"]
    assert AwesomeVersion(manifest["version"]).valid


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_brand_icon(name: str, size: int) -> None:
    """The Marketplace needs an icon, in the sizes Home Assistant shows."""
    data = (INTEGRATION / "brand" / name).read_bytes()

    assert data.startswith(PNG_SIGNATURE)
    width, height = (int.from_bytes(data[at : at + 4]) for at in (16, 20))
    assert (width, height) == (size, size)


def test_readme_installs_this_repository() -> None:
    """The button and the link must not install another version."""
    readme = (ROOT / "README.md").read_text()

    assert "owner=AnthonyBe&repository=dolphin-robot-home-assistant" in readme
    assert f"enter `{REPOSITORY}`" in readme


def test_minimum_home_assistant_is_the_tested_one() -> None:
    """The version promised to users is the one the main tests run on."""
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    readme = (ROOT / "README.md").read_text()

    assert f"homeassistant=={minimum}" in project["project"]["dependencies"]
    assert f"pytest-homeassistant=={minimum}" in project["dependency-groups"]["dev"]
    assert f"You need Home Assistant {minimum.removesuffix('.0')} or newer." in readme


def test_readme_exclusions_are_paired() -> None:
    """An unclosed one would hide the rest of the README in the Marketplace."""
    markers = re.findall(
        r"<!--\s*ha-marketplace:exclude-(start|end)\s*-->",
        (ROOT / "README.md").read_text(),
    )

    assert markers
    assert markers == ["start", "end"] * (len(markers) // 2)
