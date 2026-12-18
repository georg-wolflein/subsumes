"""What a change does to a schema: the two checks, and what each of them says.

The old version of a schema is ``old`` and the changed one ``new`` in every name. The library
names its arguments ``a`` and ``b``, and which is which depends on the direction:

- ``backward`` is ``subsumes(new, old)``: the schema accepts everything it did.
- ``forward`` is ``subsumes(old, new)``: the schema accepts nothing new.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, assert_never

from subsumes import (
    Budget,
    Json,
    No,
    RegexDialect,
    SchemaError,
    Side,
    Unknown,
    Unrepresentable,
    Unsupported,
    Yes,
    subsumes,
)

type Direction = Literal["backward", "forward"]
"""One of the two questions that are asked of a change."""


@dataclass(frozen=True, slots=True)
class Undecided:
    """There is no answer."""

    reason: str
    """Why not, to follow "is not decided:" in a sentence."""


type Outcome = Yes | No | Unrepresentable | Undecided
"""What one check of a change says."""


@dataclass(frozen=True, slots=True)
class Settings:
    """How the library is to check, which the caller may specify. The defaults are its own."""

    budget: int | None = None
    """The work that each check may take, in steps, or ``None`` for the default."""

    regex_dialect: RegexDialect = "ecma262"
    """The dialect that every ``pattern`` is read in, in both versions of a schema."""


def read(text: bytes) -> Json:
    """Decode a file as JSON. The comparison checks that it is a schema."""
    try:
        return json.loads(text.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ValueError("the file is not UTF-8") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"the file is not JSON: {error}") from error
    except RecursionError as error:
        raise ValueError("the file is nested too deep") from error


def describe_error(error: SchemaError) -> str:
    """Describe the fault beside the file name, which already identifies the input."""
    return f"{error.location or 'the root value'} {error.detail}"


@dataclass(frozen=True, slots=True)
class Changed:
    """The two answers for a pair of schemas."""

    path: str
    backward: Outcome
    forward: Outcome

    def outcomes(self) -> Mapping[Direction, Outcome]:
        """Both outcomes in report order, backward first."""
        return {"backward": self.backward, "forward": self.forward}


@dataclass(frozen=True, slots=True)
class Added:
    """A file that only the new commit has, so there is nothing to compare it with."""

    path: str


@dataclass(frozen=True, slots=True)
class Deleted:
    """A file that only the old commit has."""

    path: str


@dataclass(frozen=True, slots=True)
class Invalid:
    """A file whose new version is no schema that the library reads."""

    path: str
    message: str
    """Why not, as a sentence without its full stop."""


type Entry = Changed | Added | Deleted | Invalid
"""What happened to one file."""


def check(direction: Direction, old: Json, new: Json, settings: Settings) -> Outcome:
    """Asks the library the question of ``direction`` about a change from ``old`` to ``new``."""
    match direction:
        case "backward":
            a, b = new, old
            names: dict[Side, Literal["old", "new"]] = {"a": "new", "b": "old"}
        case "forward":
            a, b = old, new
            names = {"a": "old", "b": "new"}
        case _ as never:
            assert_never(never)
    verdict = subsumes(a, b, budget=settings.budget, regex_dialect=settings.regex_dialect)
    match verdict:
        case Yes() | No():
            return verdict
        case Unknown(reason):
            match reason:
                case Unsupported(side, location):
                    return Undecided(f"{location} in the {names[side]} version is not supported")
                case Unrepresentable():
                    return reason
                case Budget():
                    return Undecided("the check ran out of its budget")
                case _ as never:
                    assert_never(never)
        case _ as never:
            assert_never(never)


def compare(path: str, old: bytes | None, new: bytes | None, settings: Settings) -> Entry | None:
    """What happened to the file at ``path``, or ``None`` if it holds the schema that it did.

    Args:
        path: The path of the file.
        old: Its text in the old commit, or ``None`` if the commit does not have it.
        new: Its text in the checkout, or ``None`` if it is not there.
        settings: How the library is to check.
    """
    if old == new:
        return None
    if new is None:
        return Deleted(path)
    if old is None:
        return Added(path)
    try:
        new_value = read(new)
    except ValueError as error:
        return Invalid(path, str(error))
    try:
        old_value = read(old)
    except ValueError as error:
        return _invalid_old(path, str(error), new_value)

    # The backward check reads both schemas. Only then can a formatting change be ignored.
    try:
        backward = check("backward", old_value, new_value, settings)
    except SchemaError as error:
        if error.side == "a":
            return Invalid(path, describe_error(error))
        return _invalid_old(path, describe_error(error), new_value)
    # JSON distinguishes 1 from true, which Python considers equal.
    if json.dumps(old_value, sort_keys=True) == json.dumps(new_value, sort_keys=True):
        return None
    return Changed(path, backward, check("forward", old_value, new_value, settings))


def _invalid_old(path: str, message: str, new: Json) -> Invalid | Changed:
    """A fault in the old file can hide one in the new file, which takes precedence."""
    try:
        # The library reads both schemas before spending any budget on comparison.
        subsumes(True, new, budget=0)
    except SchemaError as error:
        return Invalid(path, describe_error(error))
    undecided = Undecided(f"the old version is no schema ({message})")
    return Changed(path, undecided, undecided)
