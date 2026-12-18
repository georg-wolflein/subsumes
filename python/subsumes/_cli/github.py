"""GitHub Actions annotations, summary and step outputs for subsumes diff --github."""

import os
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, assert_never

from subsumes._cli.compare import Entry
from subsumes._cli.markdown import render
from subsumes._cli.policy import Policy
from subsumes._cli.report import describe, findings


def report(entries: Sequence[Entry], policy: Policy) -> None:
    """Emit annotations in the log and write reports to the files provided by the runner."""
    for entry in entries:
        for line in describe(entry):
            print("- " + line)
        for severity, message in findings(entry, policy):
            match severity:
                case "fails":
                    print(command("error", message, file=entry.path))
                case "warns":
                    print(command("warning", message, file=entry.path))
                case _ as never:
                    assert_never(never)
    if not entries:
        print("No schema changed.")

    markdown = render(entries, policy)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(markdown)
    if outputs := os.environ.get("GITHUB_OUTPUT"):
        with Path(outputs).open("a", encoding="utf-8", newline="\n") as file:
            if directory := os.environ.get("RUNNER_TEMP"):
                with NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=directory,
                    prefix="subsumes-report-",
                    suffix=".md",
                    delete=False,
                ) as output:
                    output.write(markdown)
                file.write(f"report={output.name}\n")
            file.write(f"changed={len(entries)}\n")


def command(
    kind: Literal["error", "warning", "notice"], message: str, *, file: str | None = None
) -> str:
    """A workflow command that shows ``message`` in the run, next to ``file`` if one is given."""
    data = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if file is None:
        return f"::{kind}::{data}"
    name = file.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    name = name.replace(":", "%3A").replace(",", "%2C")
    return f"::{kind} file={name},title=Schema compatibility::{data}"
