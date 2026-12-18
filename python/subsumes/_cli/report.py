"""Plain text reports and diagnostics for schema compatibility checks."""

import json
from collections.abc import Sequence
from typing import assert_never

from subsumes import Json, No, Unrepresentable, Yes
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
from subsumes._cli.policy import Compatibility, Level, Policy, Severity

QUESTION: dict[Direction, str] = {
    "backward": "accepts everything it did",
    "forward": "accepts nothing new",
}
"""What each direction asks of a schema, to follow its name in a sentence."""

VERB: dict[Direction, str] = {
    "backward": "no longer accepts",
    "forward": "newly accepts",
}


def text_report(entries: Sequence[Entry], compatibility: Compatibility, level: Level) -> str:
    """The full comparison as plain text, followed by the policy result."""
    lines = [line for entry in entries for line in describe(entry)]
    if not entries:
        lines.append("No schema changed.")
    lines.append(f"Compatibility ({compatibility}): {level}")
    return "\n".join(lines)


def describe(entry: Entry) -> Sequence[str]:
    """What happened to a file as lines of plain text, with every example in full."""
    match entry:
        case Changed():
            lines = [
                f"{entry.path}: {direction} ({QUESTION[direction]}): {_plainly(outcome)}"
                for direction, outcome in entry.outcomes().items()
            ]
        case Added():
            lines = [f"{entry.path}: new file, nothing to compare it with"]
        case Deleted():
            lines = [f"{entry.path}: deleted"]
        case Invalid():
            lines = [f"{entry.path}: no schema that the library reads: {entry.message}"]
        case _ as never:
            assert_never(never)
    return [line.replace("\r", "\\r").replace("\n", "\\n") for line in lines]


def findings(entry: Entry, policy: Policy, *, limit: int = 200) -> Sequence[tuple[Severity, str]]:
    """Warnings and failures for a file, with examples cut after ``limit`` characters."""
    match entry:
        case Changed():
            found: list[tuple[Severity, str]] = []
            for direction, outcome in entry.outcomes().items():
                level = policy.level(direction, outcome)
                if level != "passes" and not isinstance(outcome, Yes):
                    found.append((level, _finding(direction, outcome, limit)))
            return found
        case Invalid():
            level = policy.judge(entry)
            if level == "passes":
                return []
            return [(level, f"No schema that the library reads: {entry.message}")]
        case Added() | Deleted():
            return []
        case _ as never:
            assert_never(never)


def _finding(direction: Direction, outcome: No | Unrepresentable | Undecided, limit: int) -> str:
    verb = VERB[direction]
    match outcome:
        case Unrepresentable():
            return f"The schema {verb} some instance, of which no example can be given"
        case No(example):
            return f"The schema {verb} {truncate(example_text(example), limit)}"
        case Undecided():
            return f"Whether the schema {QUESTION[direction]} is not decided: {outcome.reason}"
        case _ as never:
            assert_never(never)


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + " …"


def example_text(example: Json) -> str:
    """An example as JSON on one line, with every character outside ASCII escaped."""
    return json.dumps(example, ensure_ascii=True)


def _plainly(outcome: Outcome) -> str:
    match outcome:
        case Yes():
            return "yes"
        case Unrepresentable():
            return "no, and no example can be given"
        case No(example):
            return f"no (counterexample: {example_text(example)})"
        case Undecided():
            return f"not decided: {outcome.reason}"
        case _ as never:
            assert_never(never)
