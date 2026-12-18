"""GitHub Actions annotations, summary and step outputs for subsumes diff --github."""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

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
            print(command("error" if severity == "fails" else "warning", message, file=entry.path))
    if not entries:
        print("No schema changed.")

    markdown = render(entries, policy)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(markdown)
    if outputs := os.environ.get("GITHUB_OUTPUT"):
        with Path(outputs).open("a", encoding="utf-8", newline="\n") as file:
            if directory := os.environ.get("RUNNER_TEMP"):
                path = Path(directory) / "subsumes-report.md"
                path.write_text(markdown, encoding="utf-8")
                file.write(f"report={path}\n")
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
