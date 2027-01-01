"""
Check the version to release and write its notes, for the Release workflow.

The notes are the version's changelog section, which Home Assistant shows to
users when they update.

Usage: python -m scripts.release NOTES_FILE
"""

import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

from scripts.check import ROOT, check_versions, read_version

BETA_NOTE = (
    "This is a beta, to try the changes on real devices. "
    "Back up Home Assistant before you install it."
)
RULE = r"[-=_*]{3,}\s*$"  # A line under a heading, or between sections
# Lines that start something new, so they never join the line before
STARTS_BLOCK = re.compile(rf"\s*([-*+]\s|#{{1,6}}\s|\d+[.)]\s|[>|<]|\[[^]]+\]:|{RULE})")
# Lines that the next one never joins: headings, rules, tables, HTML and forced
# line breaks
ENDS_BLOCK = re.compile(rf"\s*(#{{1,6}}\s|[|<]|{RULE})|.*(\s\s|\\)$")
FENCE = re.compile(r"\s*(`{3,}|~{3,})")


def mark_code(text: str) -> Iterator[tuple[str, bool]]:
    """Yield each line, and whether it belongs to a fenced code block."""
    fence = ""
    for line in text.splitlines():
        if fence:
            yield line, True
            if line.strip() == fence:
                fence = ""
        elif opening := FENCE.match(line):
            fence = opening.group(1)
            yield line, True
        else:
            yield line, False


def unwrap(text: str) -> str:
    """
    Put each paragraph and list item on one line.

    GitHub shows every line break in a release's notes, unlike in a file. This
    knows the Markdown that changelogs use, but not code blocks made by
    indenting, nor tables without a leading "|".
    """
    lines: list[str] = []
    joinable = False
    for line, is_code in mark_code(text):
        if joinable and not is_code and line.strip() and not STARTS_BLOCK.match(line):
            lines[-1] += f" {line.lstrip()}"
        else:
            lines.append(line)
        joinable = (
            not is_code and bool(line.strip()) and not ENDS_BLOCK.match(lines[-1])
        )
    return "\n".join(lines)


def sections(changelog: str) -> list[tuple[str, str]]:
    """Return the heading and text of each version, in order."""
    found: list[tuple[str, list[str]]] = []
    for line, is_code in mark_code(changelog):
        if line.startswith("## ") and not is_code:
            found.append((line.removeprefix("## ").strip(), []))
        elif found:
            found[-1][1].append(line)
    return [(heading, "\n".join(lines).strip()) for heading, lines in found]


def release_notes(changelog: str, version: str) -> str:
    """Return the notes for the version, which must be the changelog's newest."""
    if any("<!--" in line for line, is_code in mark_code(changelog) if not is_code):
        raise ValueError("CHANGELOG.md has a comment, which could hide changes")
    versions = sections(changelog)
    if any(heading.lower().startswith("unreleased") for heading, _ in versions):
        raise ValueError("CHANGELOG.md still has changes under Unreleased")
    newest, text = versions[0] if versions else ("missing", "")
    if newest != version:
        raise ValueError(
            f"The newest heading in CHANGELOG.md is {newest}, not {version}"
        )
    if all(line.startswith("#") for line in text.splitlines() if line.strip()):
        raise ValueError(f"CHANGELOG.md says nothing about {version}")
    notes = unwrap(text)
    if is_beta(version):
        notes = f"{BETA_NOTE}\n\n{notes}"
    return f"{notes}\n"


def is_beta(version: str) -> bool:
    """Return whether the Marketplace should only offer this to testers."""
    return "b" in version


def main() -> int:
    """Write the notes file and the workflow's outputs."""
    version = read_version()
    agrees, detail = check_versions()
    if not agrees:
        print(f"Versions: {detail}")
        return 1
    try:
        notes = release_notes((ROOT / "CHANGELOG.md").read_text("utf-8"), version)
    except ValueError as error:
        print(error)
        return 1

    Path(sys.argv[1]).write_text(notes, "utf-8")
    outputs = f"version={version}\nprerelease={str(is_beta(version)).lower()}\n"
    print(f"{outputs}\n{notes}")
    if path := os.environ.get("GITHUB_OUTPUT"):
        with Path(path).open("a", encoding="utf-8") as file:
            file.write(outputs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
