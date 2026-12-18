"""Compare two schemas or the schemas in a working tree with a Git commit."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, assert_never

from subsumes import Json, SchemaError
from subsumes._cli import github
from subsumes._cli.base import Base, GitError, patterns
from subsumes._cli.compare import Changed, Entry, Settings, check, describe_error, read
from subsumes._cli.policy import Policy, gravest
from subsumes._cli.report import text_report


def budget(text: str) -> int | None:
    """The native checker takes an unsigned 64-bit step count."""
    text = text.strip()
    if not text:
        return None
    if text.isascii() and text.isdecimal():
        digits = text.lstrip("0") or "0"
        if len(digits) <= 20 and (value := int(digits)) < 2**64:
            return value
    raise argparse.ArgumentTypeError("expected a whole number between 0 and 18446744073709551615")


def _read(path: Path) -> Json:
    try:
        return read(path.read_bytes())
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _check(old: Path, new: Path, settings: Settings) -> Changed:
    before, after = _read(old), _read(new)
    try:
        backward = check("backward", before, after, settings)
    except SchemaError as error:
        path = new if error.side == "a" else old
        raise ValueError(f"{path}: {describe_error(error)}") from error
    return Changed(str(new), backward, check("forward", before, after, settings))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subsumes",
        description=__doc__,
        epilog="Exit codes: 0 passed, 1 failed compatibility, 2 input or execution error.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="compare two JSON schema files")
    check.add_argument("old", type=Path, help="original schema")
    check.add_argument("new", type=Path, help="replacement schema")
    diff = commands.add_parser("diff", help="compare local files with a Git revision")
    diff.add_argument("--base", default="HEAD", help="local Git revision (default: HEAD)")
    diff.add_argument("files", nargs="+", help="quoted file globs, e.g. 'schemas/**/*.json'")
    diff.add_argument(
        "--github",
        action="store_true",
        help="emit GitHub annotations, a step summary and step outputs",
    )
    for command in (check, diff):
        command.add_argument(
            "--compatibility",
            choices=["backward", "forward", "full", "none"],
            default="backward",
            help="keep old instances valid (backward, default), accept no new instances "
            "(forward), require both (full), or only report (none)",
        )
        command.add_argument(
            "--unknown",
            choices=["fail", "warn"],
            default="fail",
            help="how to treat an undecided required check (default: fail)",
        )
        command.add_argument(
            "--regex-dialect",
            choices=["ecma262", "rust"],
            default="ecma262",
            help="regular expression syntax for both schemas (default: ecma262)",
        )
        command.add_argument("--budget", type=budget, help="maximum work per direction in steps")
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    policy = Policy(options.compatibility, options.unknown)
    settings = Settings(options.budget, options.regex_dialect)
    github_output = options.command == "diff" and options.github
    entries: Sequence[Entry]
    try:
        operation: Literal["check", "diff"] = options.command
        match operation:
            case "check":
                entries = [_check(options.old, options.new, settings)]
            case "diff":
                files = patterns(options.files)
                if github_output and options.base == "0" * 40:
                    print(github.command("notice", "There is no earlier commit to compare with."))
                    entries = []
                else:
                    base = Base.find(Path.cwd(), options.base)
                    entries = base.changes(files, settings)
            case _ as never:
                assert_never(never)
        level = gravest(policy.judge(entry) for entry in entries)
        if github_output:
            github.report(entries, policy)
        else:
            print(text_report(entries, policy.compatibility, level))
        return 1 if level == "fails" else 0
    except (OSError, ValueError, GitError) as error:
        if github_output:
            print(github.command("error", str(error)))
        else:
            print(f"subsumes: {error}", file=sys.stderr)
        return 2
