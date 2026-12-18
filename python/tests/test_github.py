"""GitHub annotations, summary and step outputs from the diff command."""

import subprocess
from pathlib import Path

import pytest

from subsumes import No, Yes
from subsumes._cli.compare import Changed
from subsumes._cli.github import command, report
from subsumes._cli.main import main
from subsumes._cli.policy import Policy

DIFF = ["diff", "--github", "*.json"]


@pytest.fixture(autouse=True)
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "outputs"))


@pytest.fixture
def schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tracked schema narrowed in the working tree."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.chdir(tmp_path)
    path = Path("number.json")
    path.write_text('{"type":"integer"}')
    subprocess.run(["git", "init", "--quiet"], check=True)
    subprocess.run(["git", "add", "number.json"], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "base",
        ],
        check=True,
    )
    path.write_text('{"type":"integer","minimum":0}')
    return path


def test_a_failed_check_still_publishes_the_report(
    schema: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(DIFF) == 1
    report_line, changed = (tmp_path / "outputs").read_text(encoding="utf-8").splitlines()
    assert changed == "changed=1"
    assert report_line.startswith("report=")
    markdown = Path(report_line.removeprefix("report="))
    assert markdown.parent == tmp_path
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert summary == markdown.read_text(encoding="utf-8")
    assert "| `number.json` | :x: | :white_check_mark: |" in summary
    assert capsys.readouterr().out.splitlines() == [
        "- number.json: backward (accepts everything it did): no (counterexample: -1)",
        "- number.json: forward (accepts nothing new): yes",
        "::error file=number.json,title=Schema compatibility::The schema no longer accepts -1",
    ]


def test_reports_from_two_steps_remain_available(schema: Path, tmp_path: Path) -> None:
    assert main(DIFF) == 1
    schema.write_text('{"type":"integer"}')
    assert main(DIFF) == 0
    first, second = [
        Path(line.removeprefix("report="))
        for line in (tmp_path / "outputs").read_text(encoding="utf-8").splitlines()
        if line.startswith("report=")
    ]
    assert first != second
    assert "number.json" in first.read_text(encoding="utf-8")
    assert "No schema changed." in second.read_text(encoding="utf-8")


def test_an_unchanged_checkout_signals_comment_removal(schema: Path, tmp_path: Path) -> None:
    schema.write_text('{"type":"integer"}')
    assert main(DIFF) == 0
    assert "changed=0" in (tmp_path / "outputs").read_text().splitlines()
    assert "No schema changed." in (tmp_path / "summary").read_text()


def test_only_required_directions_get_annotations(
    schema: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([*DIFF, "--compatibility", "forward"]) == 0
    assert "::" not in capsys.readouterr().out


def test_an_undecided_check_can_warn(schema: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*DIFF, "--budget", "0", "--unknown", "warn"]) == 0
    assert "::warning file=number.json" in capsys.readouterr().out


def test_invalid_schema_annotation(schema: Path, capsys: pytest.CaptureFixture[str]) -> None:
    schema.write_text("{")
    assert main(DIFF) == 1
    assert (
        "::error file=number.json,title=Schema compatibility::No schema" in capsys.readouterr().out
    )


def test_a_path_cannot_write_a_command_to_the_log(capsys: pytest.CaptureFixture[str]) -> None:
    entry = Changed("schemas/a\n::error::b,c:d.json", No(-1), Yes())
    report([entry], Policy("backward", "fail"))
    assert capsys.readouterr().out.splitlines() == [
        "- schemas/a\\n::error::b,c:d.json: backward (accepts everything it did): "
        "no (counterexample: -1)",
        "- schemas/a\\n::error::b,c:d.json: forward (accepts nothing new): yes",
        "::error file=schemas/a%0A%3A%3Aerror%3A%3Ab%2Cc%3Ad.json,title=Schema compatibility::"
        "The schema no longer accepts -1",
    ]


@pytest.mark.parametrize("target", ["report", "summary", "outputs"])
def test_a_write_error_ends_the_step(
    schema: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    target: str,
) -> None:
    if target == "report":
        monkeypatch.setenv("RUNNER_TEMP", str(tmp_path / "missing"))
    else:
        (tmp_path / target).mkdir()
    assert main(DIFF) == 2
    assert capsys.readouterr().out.splitlines()[-1].startswith("::error::")


def test_only_a_full_zero_sha_signals_a_new_branch(
    schema: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    subprocess.run(["git", "branch", "0"], check=True)
    assert main([*DIFF, "--base", "0"]) == 1
    assert main([*DIFF, "--base", "0" * 40]) == 0
    assert "::notice::There is no earlier commit to compare with." in capsys.readouterr().out


@pytest.mark.parametrize("pattern", ["/etc/*.json", "../*.json"])
def test_an_input_error_has_no_report(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    pattern: str,
) -> None:
    assert main(["diff", "--github", pattern]) == 2
    assert f"::error::the pattern {pattern!r} must be relative" in capsys.readouterr().out
    assert not (tmp_path / "outputs").exists()


def test_plain_diff_leaves_runner_files_alone(schema: Path, tmp_path: Path) -> None:
    assert main(["diff", "*.json"]) == 1
    for name in ("summary", "outputs"):
        assert not (tmp_path / name).exists()
    assert not list(tmp_path.glob("*.md"))


def test_check_does_not_accept_github() -> None:
    with pytest.raises(SystemExit) as error:
        main(["check", "--github", "before.json", "after.json"])
    assert error.value.code == 2


def test_annotations_work_outside_a_runner(
    schema: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT", "RUNNER_TEMP"):
        monkeypatch.delenv(name)
    assert main(DIFF) == 1
    assert "::error file=number.json" in capsys.readouterr().out


def test_a_message_is_one_line() -> None:
    assert command("warning", "50%\r\nof it") == "::warning::50%25%0D%0Aof it"
