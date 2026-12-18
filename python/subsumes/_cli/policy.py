"""What the policy requires of a change, and which changes fall short of it."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, assert_never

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

type Compatibility = Literal["backward", "forward", "full", "none"]
"""Which of the two questions must be answered with yes."""

type OnUnknown = Literal["fail", "warn"]
"""What a required question without an answer does."""

type Severity = Literal["warns", "fails"]
"""The outcomes that warrant a finding."""

type Level = Literal["passes"] | Severity
"""What an outcome means for the policy."""


def gravest(levels: Iterable[Level]) -> Level:
    """The level that decides, where several outcomes each have one."""
    found = set(levels)
    if "fails" in found:
        return "fails"
    return "warns" if "warns" in found else "passes"


@dataclass(frozen=True, slots=True)
class Policy:
    """What the policy requires.

    The check fails when a required question is not answered with yes: on a no, on a schema
    that the library does not read, and on a question without an answer unless ``unknown`` is
    ``warn``. Where nothing is required, nothing fails.
    """

    compatibility: Compatibility
    unknown: OnUnknown

    def required(self) -> Sequence[Direction]:
        """The questions that must be answered with yes."""
        match self.compatibility:
            case "backward":
                return ["backward"]
            case "forward":
                return ["forward"]
            case "full":
                return ["backward", "forward"]
            case "none":
                return []
            case _ as never:
                assert_never(never)

    def level(self, direction: Direction, outcome: Outcome) -> Level:
        """What ``outcome`` means as the answer to the question of ``direction``."""
        if direction not in self.required():
            return "passes"
        match outcome:
            case Yes():
                return "passes"
            case No() | Unrepresentable():
                return "fails"
            case Undecided():
                return "fails" if self.unknown == "fail" else "warns"
            case _ as never:
                assert_never(never)

    def judge(self, entry: Entry) -> Level:
        """What happened to a file, as the policy sees it."""
        match entry:
            case Changed():
                return gravest(
                    self.level(direction, outcome)
                    for direction, outcome in entry.outcomes().items()
                )
            case Invalid():
                return "fails" if self.required() else "passes"
            case Added() | Deleted():
                return "passes"
            case _ as never:
                assert_never(never)
