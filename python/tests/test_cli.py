"""The installed command and its contract for two files and a Git working tree."""

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from subsumes._cli.base import Base, matches
from subsumes._cli.main import main


@pytest.fixture(autouse=True)
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    Path("old.json").write_text('{"type":"integer"}')
    Path("new.json").write_text('{"type":"integer","minimum":0}')


@pytest.mark.parametrize("command", [["subsumes"], [sys.executable, "-m", "subsumes"]])
def test_installed_entry_points(command: Sequence[str]) -> None:
    result = subprocess.run(
        [*command, "check", "old.json", "new.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "new.json: backward (accepts everything it did): no (counterexample: -1)",
        "new.json: forward (accepts nothing new): yes",
        "Compatibility (backward): fails",
    ]


def test_check_compares_even_identical_inputs(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "old.json", "old.json"]) == 0
    out = capsys.readouterr().out
    assert "backward (accepts everything it did): yes" in out
    assert "forward (accepts nothing new): yes" in out


def test_the_required_direction_determines_the_exit_code(
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = ["check", "old.json", "new.json"]
    assert main([*args, "--compatibility", "forward"]) == 0
    output = capsys.readouterr().out
    assert "backward (accepts everything it did): no (counterexample: -1)" in output
    assert "Compatibility (forward): passes" in output
    assert main([*args, "--compatibility", "full"]) == 1
    assert main([*args, "--compatibility", "none"]) == 0


def test_warning_keeps_the_unknown_verdict(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["check", "old.json", "new.json", "--budget", "0"]
    assert main(args) == 1
    capsys.readouterr()
    assert main([*args, "--unknown", "warn"]) == 0
    report = capsys.readouterr().out
    assert (
        "backward (accepts everything it did): not decided: the check ran out of its budget"
        in report
    )
    assert "Compatibility (backward): warns" in report


def test_regex_dialect_controls_the_comparison(capsys: pytest.CaptureFixture[str]) -> None:
    Path("old.json").write_text(r'{"pattern":"^\\d+$"}')
    Path("new.json").write_text('{"pattern":"^[0-9]+$"}')
    args = ["check", "old.json", "new.json"]
    assert main(args) == 0
    assert main([*args, "--regex-dialect", "rust"]) == 1
    assert r'"\u0660"' in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--budget", "-1"),
        ("--budget", "1.5"),
        ("--budget", "many"),
        ("--budget", str(2**64)),
        ("--compatibility", "sideways"),
        ("--unknown", "pass"),
        ("--regex-dialect", "pcre"),
    ],
)
def test_invalid_options(option: str, value: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(["check", "old.json", "new.json", option, value])
    assert error.value.code == 2
    if option == "--budget":
        assert (
            "expected a whole number between 0 and 18446744073709551615" in capsys.readouterr().err
        )


@pytest.mark.parametrize("path", ["missing.json", "bad.json"])
def test_unreadable_inputs(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    Path("bad.json").write_text("{")
    assert main(["check", path, "new.json"]) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert path in output.err


@pytest.mark.parametrize("path", ["old.json", "new.json"])
@pytest.mark.parametrize("content", ['{"type":1}', '{"const":NaN}'])
def test_check_names_the_input_at_fault(
    path: str, content: str, capsys: pytest.CaptureFixture[str]
) -> None:
    Path(path).write_text(content)
    assert main(["check", "old.json", "new.json"]) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith(f"subsumes: {path}: #/")
    assert "in schema" not in output.err


def git(*args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        check=True,
        capture_output=True,
    )


def test_only_an_invalid_old_version_can_be_downgraded_to_a_warning(
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    path = Path("old.json")
    path.write_text('{"type":1}')
    git("add", "old.json")
    git("commit", "-m", "before")
    args = ["diff", "--unknown", "warn", "old.json"]
    path.write_text("true")
    assert main(args) == 0
    assert "the old version is no schema" in capsys.readouterr().out
    path.write_text('{"$ref":"#/missing"}')
    assert main(args) == 1
    assert "#/$ref refers to #/missing" in capsys.readouterr().out


def test_diff_uses_the_working_tree_and_tracks_deletions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    git("add", ".")
    git("commit", "-m", "before")
    Path("new.json").replace("old.json")
    git("add", "-A")
    git("commit", "-m", "after")
    args = ["diff", "**/*.json"]
    assert main(args) == 0
    assert capsys.readouterr().out.splitlines() == [
        "No schema changed.",
        "Compatibility (backward): passes",
    ]
    Path("sub").mkdir()
    Path("sub/generated.json").write_text("true")
    assert main([*args, "--base", "HEAD~1"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "new.json: deleted",
        "old.json: backward (accepts everything it did): no (counterexample: -1)",
        "old.json: forward (accepts nothing new): yes",
        "sub/generated.json: new file, nothing to compare it with",
        "Compatibility (backward): fails",
    ]


def test_diff_matches_overlapping_globs_once_and_accepts_leading_dashes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    git("commit", "--allow-empty", "-m", "before")
    Path("-schema.json").write_text("true")
    Path("a space.json").write_text("false")
    assert main(["diff", "--", "-schema.json", "a *.json", "*space.json"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "-schema.json: new file, nothing to compare it with",
        "a space.json: new file, nothing to compare it with",
        "Compatibility (backward): passes",
    ]


def test_diff_skips_links_in_the_commit_and_the_working_tree(
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    git("config", "core.symlinks", "true")
    try:
        Path("link.json").symlink_to("old.json")
    except OSError as error:
        pytest.skip(f"Cannot create symlinks on this system: {error}")
    git("add", "old.json", "link.json")
    git("commit", "-m", "tracked link")
    Path("other.json").symlink_to("old.json")
    assert main(["diff", "link.json", "other.json"]) == 0
    assert capsys.readouterr().out.startswith("No schema changed.")


def test_diff_skips_a_symlinked_directory_in_a_pattern(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    Path("checkout").mkdir()
    monkeypatch.chdir("checkout")
    git("init", "--quiet")
    git("commit", "--allow-empty", "-m", "before")
    try:
        Path("schemas").symlink_to("..", target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Cannot create symlinks on this system: {error}")
    assert main(["diff", "schemas/*.json"]) == 0
    assert capsys.readouterr().out.startswith("No schema changed.")


def test_diff_skips_a_gitlink_and_its_checkout(capsys: pytest.CaptureFixture[str]) -> None:
    git("init", "--quiet")
    git("init", "--quiet", "schemas/sub")
    Path("schemas/sub/s.json").write_text("true")
    git("-C", "schemas/sub", "add", "s.json")
    git("-C", "schemas/sub", "commit", "-m", "schema")
    git("add", "schemas/sub")
    git("commit", "-m", "gitlink")
    assert main(["diff", "schemas/**"]) == 0
    assert capsys.readouterr().out.startswith("No schema changed.")


def test_diff_descends_into_matching_folders_for_generated_files(
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    git("commit", "--allow-empty", "-m", "before")
    Path("schemas/api/v1").mkdir(parents=True)
    Path("schemas/api/v1/response.json").write_text("true")
    Path("schemas/request.json").write_text("true")
    assert main(["diff", "schemas/**"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "schemas/api/v1/response.json: new file, nothing to compare it with",
        "schemas/request.json: new file, nothing to compare it with",
        "Compatibility (backward): passes",
    ]


def test_diff_uses_paths_relative_to_the_current_directory(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git("init", "--quiet")
    Path("sub").mkdir()
    Path("old.json").rename("sub/schema.json")
    git("add", ".")
    git("commit", "-m", "before")
    Path("new.json").replace("sub/schema.json")
    monkeypatch.chdir("sub")
    assert main(["diff", "*.json"]) == 1
    assert capsys.readouterr().out.startswith("schema.json: backward")


def test_missing_revision_is_a_local_error(capsys: pytest.CaptureFixture[str]) -> None:
    git("init", "--quiet")
    git("commit", "--allow-empty", "-m", "before")
    git("branch", "remote-only")
    git("clone", "--bare", ".", "remote.git")
    git("branch", "-D", "remote-only")
    git("remote", "add", "origin", "remote.git")
    assert main(["diff", "*.json", "--base", "remote-only"]) == 2
    assert "git rev-parse failed" in capsys.readouterr().err
    assert not Path(".git/FETCH_HEAD").exists()


@pytest.mark.parametrize(
    ("path", "matched"),
    [
        ("schemas/a.json", True),
        ("schemas/deep/a.json", False),
        ("schemas/a.yaml", False),
        ("Schemas/a.json", False),
        ("deep/down/b.schema.json", True),
        ("b.schema.json", True),
    ],
)
def test_globs_match_git_paths_from_the_start(path: str, matched: bool) -> None:
    assert matches(path, ["schemas/*.json", "**/*.schema.json"]) == matched


def test_missing_checkout_reports_the_directory_error(tmp_path: Path) -> None:
    with pytest.raises((FileNotFoundError, NotADirectoryError)):
        Base.find(tmp_path / "missing", "HEAD")
