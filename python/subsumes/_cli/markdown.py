"""Markdown reports for the GitHub Action.

Paths, examples and messages come from the files of a pull request, which anyone may open.
So none of them is written as Markdown: a path and an example stand in code, and a message
has its punctuation escaped.
"""

import re
from collections.abc import Sequence
from typing import assert_never

from subsumes import No, Unrepresentable, Yes
from subsumes._cli.compare import (
    Added,
    Changed,
    Deleted,
    Direction,
    Entry,
    Invalid,
    Outcome,
    Undecided,
)
from subsumes._cli.policy import Level, Policy, gravest
from subsumes._cli.report import QUESTION, VERB, example_text, truncate

ROWS = 100
"""At most this many files are rows of the table."""

BLOCKS = 20
"""At most this many examples and reasons follow the table."""

EXAMPLE = 1000
"""An example is cut after this many characters."""

DETAIL_BYTES = 64_000
"""Space for rows and blocks, leaving room for the summary, headings and comment marker."""

HOMEPAGE = "https://github.com/georg-wolflein/subsumes"

MARK: dict[Level, str] = {"passes": "", "warns": ":warning: ", "fails": ":x: "}


def render(entries: Sequence[Entry], policy: Policy) -> str:
    """The report on the files that changed, which are ``entries``."""
    if not entries:
        return "### Schema changes\n\nNo schema changed.\n"
    # Measure after escaping. Omit whole rows and blocks so that every code fence closes.
    remaining = DETAIL_BYTES
    rows: list[str] = []
    for entry in entries[:ROWS]:
        row = _row(entry, policy)
        size = len(row.encode()) + 1
        if size > remaining:
            break
        rows.append(row)
        remaining -= size
    if len(entries) > len(rows):
        rows.append(f"| and {len(entries) - len(rows)} more | | |")

    blocks: list[str] = []
    omitted = 0
    for entry in entries:
        for block in _blocks(entry):
            size = len(block.encode()) + 2
            if len(blocks) == BLOCKS or size > remaining:
                omitted += 1
                continue
            blocks.append(block)
            remaining -= size
    if omitted:
        blocks.append(f"And {omitted} more.")
    headings = " | ".join(question.capitalize() for question in QUESTION.values())
    parts = [
        "### Schema changes",
        _summary(entries, policy),
        "\n".join(
            [
                f"| Schema | {headings} |",
                "| --- | --- | --- |",
                *rows,
            ]
        ),
        *blocks,
        f"<sub>Checked by [subsumes]({HOMEPAGE}).</sub>",
    ]
    return "\n\n".join(parts) + "\n"


def _summary(entries: Sequence[Entry], policy: Policy) -> str:
    """One sentence on whether the changes meet what the policy requires."""
    match policy.compatibility:
        case "none":
            return "Nothing is required of these changes (`compatibility: none`)."
        case "backward":
            must = "accept everything it did"
        case "forward":
            must = "accept nothing new"
        case "full":
            must = "accept exactly what it did"
        case _ as never:
            assert_never(never)
    rule = f"`compatibility: {policy.compatibility}`"
    levels = [policy.judge(entry) for entry in entries]
    of = f"of {len(entries)} changed {'schema' if len(entries) == 1 else 'schemas'}"
    match gravest(levels):
        case "fails":
            count = levels.count("fails")
            verb = "does" if count == 1 else "do"
            return f":x: {count} {of} {verb} not meet {rule}: a schema must {must}."
        case "warns":
            count = levels.count("warns")
            return f":warning: {rule} is not decided for {count} {of}: a schema must {must}."
        case "passes":
            return f":white_check_mark: The changes meet {rule}: a schema must {must}."
        case _ as never:
            assert_never(never)


def _row(entry: Entry, policy: Policy) -> str:
    path = _code(entry.path).replace("|", "\\|")
    match entry:
        case Changed():
            cells = [
                MARK[policy.level(direction, outcome)] + _verdict(outcome)
                for direction, outcome in entry.outcomes().items()
            ]
        case Added():
            cells = ["new file", ""]
        case Deleted():
            cells = ["deleted", ""]
        case Invalid():
            cells = [MARK[policy.judge(entry)] + "not a schema", ""]
        case _ as never:
            assert_never(never)
    return f"| {path} | {cells[0]} | {cells[1]} |"


def _verdict(outcome: Outcome) -> str:
    match outcome:
        case Yes():
            return "Yes"
        case No() | Unrepresentable():
            return "**No**"
        case Undecided():
            return "Unknown"
        case _ as never:
            assert_never(never)


def _blocks(entry: Entry) -> Sequence[str]:
    """The paragraphs below the table that say more about a file than its row does."""
    path = _code(entry.path)
    match entry:
        case Changed(backward=Undecided(reason), forward=Undecided(same)) if reason == same:
            return [f"What the change to {path} does is not decided: {_escape(reason)}."]
        case Changed():
            return [
                block
                for direction, outcome in entry.outcomes().items()
                if (block := _block(path, direction, outcome)) is not None
            ]
        case Invalid():
            return [f"{path} is no schema that the library reads: {_escape(entry.message)}."]
        case Added() | Deleted():
            return []
        case _ as never:
            assert_never(never)


def _block(path: str, direction: Direction, outcome: Outcome) -> str | None:
    verb = VERB[direction]
    match outcome:
        case Yes():
            return None
        case Unrepresentable():
            return (
                f"{path} {verb} some instance. The library knows that there is one and "
                "cannot give it: a number that a JSON value does not hold exactly, or a "
                "value that is nested too deep."
            )
        case No(example):
            return f"{path} {verb}:\n\n{_fenced(example_text(example))}"
        case Undecided():
            asked = f"Whether {path} {QUESTION[direction]}"
            return f"{asked} is not decided: {_escape(outcome.reason)}."
        case _ as never:
            assert_never(never)


def _fenced(text: str) -> str:
    """A code block of JSON, cut at ``EXAMPLE`` characters, that no backtick in it can end."""
    note = ""
    if len(text) > EXAMPLE:
        text = truncate(text, EXAMPLE)
        note = f"\n\nCut after {EXAMPLE:,} characters."
    fence = "`" * max(3, _longest_run(text) + 1)
    return f"{fence}json\n{text}\n{fence}{note}"


def _code(text: str) -> str:
    """Inline code that holds ``text``, whatever backticks are in it."""
    text = " ".join(text.splitlines()) or " "
    fence = "`" * (_longest_run(text) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _longest_run(text: str) -> int:
    """The length of the longest run of backticks in ``text``."""
    return max((len(run) for run in re.findall(r"`+", text)), default=0)


def _escape(text: str) -> str:
    """A message as plain text of one line: every character that Markdown reads is escaped."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", " ".join(text.splitlines()))
