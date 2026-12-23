"""Tests for the pull request description check."""

from __future__ import annotations

import pytest

from scripts.check_pr import STANDARDS, TEMPLATE, find_problems, parse

TEMPLATE_TEXT = TEMPLATE.read_text("utf-8")
SECTIONS = parse(TEMPLATE_TEXT)
STANDARDS_LIST = SECTIONS[STANDARDS].text.replace("[ ]", "[x]")
CHECKLIST = SECTIONS["Checklist"].text.replace("[ ]", "[x]")
FIRST = CHECKLIST.split("\n", maxsplit=1)[0]
LAST = CHECKLIST.rsplit("\n", maxsplit=1)[-1]
UNTICKED = LAST.replace("[x]", "[ ]")
TITLE = "fix: keep push updates after a reconnect"
OUTPUT = """```text
## not a heading
145 passed
```"""
BODY = f"""## Description

Push updates stopped after a reconnect.

## Type of change

- [x] Bug fix
- [ ] New feature

## Changes made

- `api.py`: refresh on every connect.

## {STANDARDS}

{STANDARDS_LIST}

## Testing

{OUTPUT}

## Breaking changes

None

## Related issues

None

## Checklist

{CHECKLIST}
"""


@pytest.mark.parametrize(
    "title", [TITLE, "feat(lock): add x", "refactor!: drop y", "release: 2.2.0"]
)
def test_complete_description_passes(title: str) -> None:
    """A complete description passes, with either kind of line ending."""
    assert find_problems(title, BODY) == []
    assert find_problems(title, BODY.replace("\n", "\r\n")) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (LAST, f"{UNTICKED}. N/A: nothing sensitive involved"),
        (LAST, f"{LAST} (checked twice)"),
        (STANDARDS_LIST, "N/A: documentation only"),
        (OUTPUT, "~~~\n145 passed\n~~~"),
        (OUTPUT, "- Live test:\n  ```\n  145 passed\n  ```"),
        (OUTPUT, "````\n```\n145 passed\n```\n````"),
        (OUTPUT, "```\n<!-- from the log\n```\n\n<!-- a comment -->"),
        ("Push updates", "```foo``` is inline code. Push updates"),
        ("Push updates", "<!--\nhidden\n--> Push updates"),
        ("Push updates", "Ignore `<!--` in code. Push updates"),
        ("Push updates", "``a ` <!--`` and <!-- hidden --> Push updates"),
    ],
)
def test_valid_variations_pass(old: str, new: str) -> None:
    """Reasons, extra detail and any Markdown code block are accepted."""
    assert old in BODY
    assert find_problems(TITLE, BODY.replace(old, new, 1)) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("## Testing", "## Tests", "'Testing' is missing"),
        ("None\n\n## Related", "<!-- x -->\n\n## Related", "'Breaking changes'"),
        ("- [x] Bug fix", "- [ ] Bug fix", "at least one type"),
        (OUTPUT, "All passed", "real output"),
        (OUTPUT, "```text\n```", "'Testing' is missing"),
        (LAST, UNTICKED, "needs a tick"),
        (LAST, f"{UNTICKED}. N/A:", "needs a tick"),
        (LAST, f"{UNTICKED}. N/A: reason", "needs a tick"),
        (LAST, "", "missing this item"),
        (LAST, FIRST, "missing this item"),
        (LAST, "- [x] a", "missing this item"),
    ],
)
def test_incomplete_description_fails(old: str, new: str, problem: str) -> None:
    """Each gap is reported as exactly one problem."""
    assert old in BODY
    problems = find_problems(TITLE, BODY.replace(old, new, 1))
    assert len(problems) == 1
    assert problem in problems[0]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (CHECKLIST, "N/A: small change"),
        (CHECKLIST, f"```\n{CHECKLIST}\n```"),
        (STANDARDS_LIST, "N/A: reason"),
        (STANDARDS_LIST, "N/A: docs\n\n" + STANDARDS_LIST.replace("[x]", "[ ]")),
        ("Push updates", "<!-- never closed\nPush updates"),
    ],
)
def test_checklists_cannot_be_bypassed(old: str, new: str) -> None:
    """Hiding or replacing a whole list is reported."""
    assert old in BODY
    assert find_problems(TITLE, BODY.replace(old, new, 1))


@pytest.mark.parametrize("title", ["Update README", "fix:", "fix : x", ""])
def test_bad_title_fails(title: str) -> None:
    """The title needs a known type and a summary."""
    assert len(find_problems(title, BODY)) == 1


def test_blank_template_and_empty_body_fail() -> None:
    """The untouched template is rejected, and so is no description at all."""
    problems = find_problems(TITLE, TEMPLATE_TEXT)
    assert "Section 'Description' is missing or empty" in problems
    assert "Tick at least one type of change" in problems
    assert len(find_problems(TITLE, "")) == len(SECTIONS) - 1
