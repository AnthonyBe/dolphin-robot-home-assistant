"""
Check that a pull request's title and description meet CONTRIBUTING.md.

Reads PR_TITLE and PR_BODY from the environment, so untrusted text never
reaches a shell. Usage: python scripts/check_pr.py
"""

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

TYPES = "feat|fix|refactor|perf|test|docs|ci|chore|release|revert"
STANDARDS = "Home Assistant quality scale and standards"
CHECKLISTS = (STANDARDS, "Checklist")
TEMPLATE = Path(__file__).parents[1] / ".github" / "pull_request_template.md"

FENCE = re.compile(r"\s*(?:[-*] +)?(`{3,}(?=[^`]*$)|~{3,})")
# Inline code, where GitHub shows a comment marker instead of starting a comment
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
BOX = re.compile(r"^\s*[-*] \[([ xX])\] +(.+?)\s*$", re.MULTILINE)
# A reason is required, and the template's placeholder isn't one.
NOT_APPLICABLE = re.compile(r"\bN/A: *(?!reason\W*$)\S")


@dataclass
class Section:
    """What a reader sees under a heading, with code blocks kept apart."""

    text: str = ""
    output: str = ""
    boxes: list[tuple[bool, str]] = field(default_factory=list)


def parse(body: str) -> dict[str, Section]:
    """Split a description into its level-two sections, as GitHub shows it."""
    sections = {"": Section()}
    current = sections[""]
    fence = ""
    in_comment = False
    for raw in body.replace("\r\n", "\n").split("\n"):
        line = raw
        if fence:
            if re.fullmatch(rf"\s*{re.escape(fence[0])}{{{len(fence)},}}\s*", line):
                fence = ""
            else:
                current.output += f"{line}\n"
            continue
        if in_comment:
            _, end, line = line.partition("-->")
            if not end:
                continue
            in_comment = False
        line = INLINE_CODE.sub(lambda code: code[0].replace("<!--", "&lt;!--"), line)
        line = re.sub(r"<!--.*?-->", "", line)
        if "<!--" in line:
            line = line.partition("<!--")[0]
            in_comment = True
        if opening := FENCE.match(line):
            fence = opening.group(1)
        elif line.startswith("## "):
            current = sections.setdefault(line[3:].strip(), Section())
        else:
            current.text += f"{line}\n"
    for section in sections.values():
        section.text = section.text.strip()
        section.output = section.output.strip()
        section.boxes = [
            (mark != " ", item) for mark, item in BOX.findall(section.text)
        ]
    return sections


def check_list(name: str, section: Section, template: Section) -> list[str]:
    """Return the items that are missing, or neither ticked nor excused."""
    if name == STANDARDS and not section.boxes and NOT_APPLICABLE.match(section.text):
        return []
    items = [item for _, item in section.boxes]
    problems = [
        f"'{name}' is missing this item: {wanted}"
        for _, wanted in template.boxes
        if not any(item.startswith(wanted) for item in items)
    ]
    problems += [
        f"'{name}' item needs a tick, or 'N/A: ' and a reason at the end: {item}"
        for ticked, item in section.boxes
        if not ticked and not NOT_APPLICABLE.search(item)
    ]
    return problems


def find_problems(title: str, body: str) -> list[str]:
    """Return everything that doesn't meet the standard."""
    problems = []
    if not re.match(rf"(?:{TYPES})(?:\([\w-]+\))?!?: \S", title):
        problems.append(f"Title must look like 'type: summary' ({TYPES})")

    template = parse(TEMPLATE.read_text("utf-8"))
    sections = parse(body)
    for name in filter(None, template):
        section = sections.get(name, Section())
        if not section.text and not section.output:
            problems.append(f"Section '{name}' is missing or empty")
        elif name == "Type of change" and not any(
            ticked for ticked, _ in section.boxes
        ):
            problems.append("Tick at least one type of change")
        elif name == "Testing" and not section.output:
            problems.append("Testing needs real output in a code block")
        elif name in CHECKLISTS:
            problems += check_list(name, section, template[name])
    return problems


def main() -> int:
    """Print any problems and return the exit status."""
    problems = find_problems(
        os.environ.get("PR_TITLE", ""), os.environ.get("PR_BODY", "")
    )
    for problem in problems:
        print(f"- {problem}")
    if not problems:
        print("The PR title and description meet the standard")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
