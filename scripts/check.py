"""
Run the local checks and print a summary to paste into a PR.

CI also runs Hassfest, the Marketplace checks and the newest Home Assistant.

Usage: uv run python scripts/check.py
"""

import json
import re
import subprocess
import sys
import sysconfig
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "custom_components/mydolphin_plus"
# Below the 95% that Home Assistant asks for. Raise it as tests are added, and
# never lower it to make a change pass
MIN_COVERAGE = 88
# 1.5.0, or 1.5.0b1 for a beta, like Home Assistant's own. It is also the tag.
# v1.4.1 was the last with a "v": remove it here at the next release
NUMBER = "(0|[1-9][0-9]*)"
VERSION = re.compile(rf"v1\.4\.1|{NUMBER}\.{NUMBER}\.{NUMBER}(b[1-9][0-9]*)?")
CHECKS = {
    "Ruff lint": ["ruff", "check", "."],
    "Ruff format": ["ruff", "format", "--check", "."],
    "Mypy strict": ["mypy"],
    "Pytest": [
        "pytest",
        "--cov=custom_components.mydolphin_plus",
        "--cov-report=term-missing",
        f"--cov-fail-under={MIN_COVERAGE}",
    ],
    # Offline, so that a token in the environment doesn't change the result
    "Workflow security": [
        "zizmor",
        "--offline",
        "--strict-collection",
        "--no-progress",
        "--color=never",
        ".github",
    ],
}


def read_version() -> str:
    """Return the version in the manifest, which Home Assistant goes by."""
    manifest = json.loads((ROOT / PACKAGE / "manifest.json").read_text("utf-8"))
    return str(manifest["version"])


def check_versions() -> tuple[bool, str]:
    """Check the manifest, pyproject and newest changelog release agree."""
    version = read_version()
    if not VERSION.fullmatch(version):
        return False, f"{version} should look like 1.5.0, or 1.5.0b1 for a beta"
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    released = re.search(
        r"^## (v?\d.*?)\s*$", (ROOT / "CHANGELOG.md").read_text("utf-8"), re.MULTILINE
    )
    # Python versions have no "v"
    prefix = "v" if version.startswith("v") else ""
    versions = {
        "manifest.json": version,
        "pyproject.toml": f"{prefix}{pyproject['project']['version']}",
        "CHANGELOG.md": released.group(1) if released else "none",
    }
    if len(set(versions.values())) == 1:
        return True, f"{version} everywhere"
    return False, ", ".join(f"{name} {version}" for name, version in versions.items())


def run(command: list[str]) -> tuple[bool, str]:
    """Run a check, echo its output and return its result and last line."""
    print(f"\n$ {' '.join(command)}", flush=True)
    if command[0] == "zizmor":
        # A program, not a module that Python can run
        path = Path(sysconfig.get_path("scripts"), "zizmor")
        if not path.exists():
            return False, "not installed: run `uv sync`"
        program = [str(path)]
    else:
        program = [sys.executable, "-m", command[0]]
    result = subprocess.run(
        [*program, *command[1:]],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    print(result.stdout, flush=True)
    lines = [line.strip("= ") for line in result.stdout.splitlines() if line.strip()]
    # Other packages can log after pytest has finished, so look for its own summary
    summaries = [
        line for line in lines if re.search(r"\d+ (passed|failed|error)", line)
    ]
    detail = (summaries or lines or ["no output"])[-1]
    if total := re.search(r"^TOTAL.*?([\d.]+)%$", result.stdout, re.MULTILINE):
        detail += f", {total.group(1)}% coverage (minimum {MIN_COVERAGE}%)"
    return result.returncode == 0, detail


def main() -> int:
    """Run all checks, even after a failure, and print the summary."""
    from homeassistant.const import __version__  # noqa: PLC0415

    results = {name: run(command) for name, command in CHECKS.items()}
    results["Versions"] = check_versions()

    print("\n--- Paste into the PR's Testing section ---")
    print("$ uv run python scripts/check.py")
    print(f"Home Assistant {__version__}, Python {sys.version.split()[0]}")
    for name, (passed, detail) in results.items():
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")
    return 0 if all(passed for passed, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
