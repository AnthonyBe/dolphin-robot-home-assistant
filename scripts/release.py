"""
Check the version to release and write its notes, for the Release workflow.

The notes are the version's changelog section, which Home Assistant shows to
users when they update.

Usage: python -m scripts.release NOTES_FILE
"""

import os
import re
import sys
from pathlib import Path

from scripts.check import ROOT, check_versions, read_version

BETA_NOTE = (
    "This is a beta, to try the changes on real devices. "
    "Back up Home Assistant before you install it."
)
ITEM = re.compile(r"\s*([-*+]|\d+[.)])\s")
HEADING = re.compile(r"#{3,6}(\s|$)")
# Markdown that joining lines could break: code blocks, quotes, tables, HTML,
# link definitions, lines under headings, and forced line breaks
UNSUPPORTED = re.compile(
    r"\s*(```|~~~|[<>|]|\[[^]]+\]:|#{1,2}\s|\s#{3,6}\s|[-=_*]{3,}\s*$)|.*(\s\s|\\)$"
)
# As a heading of any level, or alone on a line
UNRELEASED = re.compile(
    r"^ *(#+[^\w\n]*unreleased\b|[^\w\n]*unreleased[^\w\n]*$)",
    re.IGNORECASE | re.MULTILINE,
)


def newest_section(changelog: str) -> tuple[str, str, str]:
    """Return the newest version's heading and text, and the heading after it."""
    parts = re.split(r"^## (.*)$", changelog, maxsplit=2, flags=re.MULTILINE)
    _, heading, text, following, *_ = [*parts, "", "", ""]
    return heading.strip(), text.strip("\n"), following.strip()


def join_lines(text: str) -> str:
    """
    Put each paragraph and list item on one line.

    GitHub shows every line break in a release's notes, unlike in a file. Only
    headings, lists and plain text are allowed, so that this stays simple.
    """
    lines: list[str] = []
    for line in text.splitlines():
        after_text = bool(lines and lines[-1]) and not HEADING.match(lines[-1])
        if not line.strip():
            lines.append("")
        elif UNSUPPORTED.match(line) or (
            line[0].isspace() and not ITEM.match(line) and not after_text
        ):
            raise ValueError(
                "Release notes can only have headings (###), lists and plain "
                f"text. Change this line in CHANGELOG.md: {line}"
            )
        elif HEADING.match(line) or ITEM.match(line) or not after_text:
            lines.append(line)
        else:
            lines[-1] += f" {line.strip()}"
    return "\n".join(lines)


def release_notes(changelog: str, version: str) -> str:
    """Return the notes for the version, which must be the changelog's newest."""
    if "<!--" in re.sub(r"`[^`\n]*`", "", changelog):
        raise ValueError("CHANGELOG.md has a comment, which could hide changes")
    if UNRELEASED.search(changelog):
        raise ValueError("CHANGELOG.md still has changes under Unreleased")
    newest, text, following = newest_section(changelog)
    if newest != version:
        raise ValueError(
            f"The newest heading in CHANGELOG.md is {newest or 'missing'}, "
            f"not {version}"
        )
    number = re.escape(version.split("b", maxsplit=1)[0].rstrip("-"))
    if following and not re.match(
        rf"(?!v?{number}(?![\d.]))v?\d+\.\d+\.\d+\S*( to \S+)?$", following
    ):
        raise ValueError(
            f"The heading after {version} in CHANGELOG.md is {following}. It should "
            "be the version before, as the notes stop there. Use ### inside a "
            "version, and one section for a version and its betas"
        )
    notes = join_lines(text).strip("\n")
    if not any(
        re.search(r"\w", ITEM.sub("", line, count=1))
        for line in notes.splitlines()
        if not HEADING.match(line)
    ):
        raise ValueError(f"CHANGELOG.md says nothing about {version}")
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
