"""Markdown summaries, size limits and escaping for untrusted input."""

from subsumes import No, Unrepresentable, Yes
from subsumes._cli.compare import (
    Added,
    Changed,
    Deleted,
    Entry,
    Invalid,
    Undecided,
)
from subsumes._cli.markdown import BLOCKS, EXAMPLE, ROWS, render
from subsumes._cli.policy import Policy
from subsumes._cli.report import describe

UNSUPPORTED = Undecided("#/uniqueItems in the old version is not supported")


def test_a_report_has_a_row_for_each_file_and_says_more_below() -> None:
    entries: list[Entry] = [
        Changed("schemas/narrower.json", No({"a": None}), Yes()),
        Changed("schemas/wider.json", Yes(), No(-1)),
        Changed("schemas/open.json", UNSUPPORTED, Yes()),
        Changed("schemas/same.json", Yes(), Yes()),
        Added("schemas/added.json"),
        Deleted("schemas/deleted.json"),
        Invalid("schemas/invalid.json", "the file is not UTF-8"),
    ]
    assert render(entries, Policy("backward", "warn")) == (
        "### Schema changes\n"
        "\n"
        ":x: 2 of 7 changed schemas do not meet `compatibility: backward`: "
        "a schema must accept everything it did.\n"
        "\n"
        "| Schema | Accepts everything it did | Accepts nothing new |\n"
        "| --- | --- | --- |\n"
        "| `schemas/narrower.json` | :x: | :white_check_mark: |\n"
        "| `schemas/wider.json` | :white_check_mark: | :x: |\n"
        "| `schemas/open.json` | :warning: | :white_check_mark: |\n"
        "| `schemas/same.json` | :white_check_mark: | :white_check_mark: |\n"
        "| `schemas/added.json` | new file |  |\n"
        "| `schemas/deleted.json` | deleted |  |\n"
        "| `schemas/invalid.json` | :x: not a schema |  |\n"
        "\n"
        "`schemas/narrower.json` no longer accepts:\n"
        "\n"
        "```json\n"
        '{"a": null}\n'
        "```\n"
        "\n"
        "`schemas/wider.json` newly accepts:\n"
        "\n"
        "```json\n"
        "-1\n"
        "```\n"
        "\n"
        "Whether `schemas/open.json` accepts everything it did is not decided: "
        "\\#\\/uniqueItems in the old version is not supported.\n"
        "\n"
        "`schemas/invalid.json` is no schema that the library reads: the file is not UTF\\-8.\n"
        "\n"
        "<sub>Checked by [subsumes](https://github.com/georg-wolflein/subsumes).</sub>\n"
    )


class TestSummary:
    def test_changes_that_meet_what_is_required(self) -> None:
        report = render([Changed("s.json", Yes(), No(1))], Policy("backward", "fail"))
        assert (
            ":white_check_mark: The changes meet `compatibility: backward`: "
            "a schema must accept everything it did."
        ) in report

    def test_one_schema_that_does_not(self) -> None:
        report = render([Changed("s.json", Yes(), No(1))], Policy("full", "fail"))
        assert (
            ":x: 1 of 1 changed schema does not meet `compatibility: full`: "
            "a schema must accept exactly what it did."
        ) in report

    def test_an_open_question_that_may_warn(self) -> None:
        report = render([Changed("s.json", Yes(), UNSUPPORTED)], Policy("forward", "warn"))
        assert (
            ":warning: `compatibility: forward` is not decided for 1 of 1 changed schema: "
            "a schema must accept nothing new."
        ) in report

    def test_when_nothing_is_required_the_summary_does_not_judge(self) -> None:
        entries = [Changed("s.json", No(1), UNSUPPORTED), Invalid("t.json", "why")]
        report = render(entries, Policy("none", "fail"))
        summary = report.splitlines()[2]
        assert summary == "Nothing is required of these changes (`compatibility: none`)."
        assert "| `s.json` | :x: | :warning: |" in report
        assert "| `t.json` | :x: not a schema |  |" in report

    def test_no_schema_changed(self) -> None:
        assert (
            render([], Policy("backward", "fail")) == "### Schema changes\n\nNo schema changed.\n"
        )


class TestBlocks:
    def test_one_reason_for_both_questions_is_given_once(self) -> None:
        report = render([Changed("s.json", UNSUPPORTED, UNSUPPORTED)], Policy("none", "fail"))
        assert report.count("is not decided") == 1
        assert "What the change to `s.json` does is not decided: " in report

    def test_a_no_without_an_example_says_so(self) -> None:
        report = render([Changed("s.json", Unrepresentable(), Yes())], Policy("none", "fail"))
        assert "| `s.json` | :x: | :white_check_mark: |" in report
        assert "`s.json` no longer accepts some instance. The library knows" in report

    def test_an_example_that_is_null_is_shown(self) -> None:
        report = render([Changed("s.json", No(None), Yes())], Policy("none", "fail"))
        assert "```json\nnull\n```" in report

    def test_a_long_example_is_cut(self) -> None:
        long = "a" * 2 * EXAMPLE
        report = render([Changed("s.json", No(long), Yes())], Policy("none", "fail"))
        assert '```json\n"' + "a" * (EXAMPLE - 1) + " …\n```" in report
        assert "Cut after 1,000 characters." in report

    def test_a_report_of_many_files_stays_below_the_limit_of_a_comment(self) -> None:
        long = "a" * 2 * EXAMPLE
        entries = [Changed(f"schemas/{number}.json", No(long), No(long)) for number in range(500)]
        report = render(entries, Policy("full", "fail"))
        assert len(report) < 65_536
        assert f"| and {500 - ROWS} more | | |" in report
        assert f"And {2 * 500 - BLOCKS} more." in report
        assert ":x: 500 of 500 changed schemas do not meet" in report

    def test_long_paths_leave_room_for_the_summary_and_complete_rows(self) -> None:
        folder = "data/" * 140
        entries = [Added(f"{folder}{i}.json") for i in range(ROWS)]
        report = render(entries, Policy("full", "fail"))
        shown = report.count("new file")
        assert 0 < shown < len(entries)
        assert f"| and {len(entries) - shown} more | | |" in report
        assert report.count(folder) == shown
        assert len(report.encode()) < 65_536

    def test_an_oversized_message_is_omitted_after_escaping(self) -> None:
        invalid = Invalid("bad.json", "!" * 40_000)
        entries = [invalid, Changed("s.json", No(None), Yes())]
        report = render(entries, Policy("backward", "fail"))
        assert ":x: 2 of 2 changed schemas" in report
        assert "!" not in report
        assert "```json\nnull\n```" in report
        assert "And 1 more." in report
        assert len(report.encode()) < 65_536
        assert invalid.message in describe(invalid)[0]

    def test_rows_and_examples_share_the_same_budget(self) -> None:
        folder = "data/" * 100
        entries = [Changed(f"{folder}{i}.json", No("a" * EXAMPLE), Yes()) for i in range(ROWS)]
        report = render(entries, Policy("backward", "fail"))
        shown = report.count("```json")
        assert 0 < shown < BLOCKS
        assert report.count("```") == 2 * shown
        assert f"And {len(entries) - shown} more" in report
        assert len(report.encode()) < 65_536


class TestNothingIsReadAsMarkdown:
    def test_an_example_cannot_end_its_code_block(self) -> None:
        example = "```\n@someone [a link](https://example.com)"
        report = render([Changed("s.json", No(example), Yes())], Policy("none", "fail"))
        assert '````json\n"```\\n@someone [a link](https://example.com)"\n````' in report

    def test_an_example_holds_no_character_outside_ascii(self) -> None:
        report = render([Changed("s.json", No("‮"), Yes())], Policy("none", "fail"))
        assert '"\\u202e"' in report

    def test_a_path_stands_in_code_whatever_it_holds(self) -> None:
        report = render([Added("a`b|c\n[d](e).json")], Policy("none", "fail"))
        assert "| ``a`b\\|c [d](e).json`` | new file |  |" in report

    def test_a_path_of_backticks_alone_stands_in_code(self) -> None:
        assert "| `` ` `` | deleted |  |" in render([Deleted("`")], Policy("none", "fail"))

    def test_a_message_has_its_punctuation_escaped(self) -> None:
        invalid = Invalid(
            "s.json", "#/$ref refers to [x](y)<b>`z`\n# big, which resolves to nothing"
        )
        report = render([invalid], Policy("none", "fail"))
        assert (
            "`s.json` is no schema that the library reads: \\#\\/\\$ref refers to "
            "\\[x\\]\\(y\\)\\<b\\>\\`z\\` \\# big\\, which resolves to nothing."
        ) in report

    def test_a_reason_has_its_punctuation_escaped(self) -> None:
        reason = Undecided("#/properties/*a*/uniqueItems in the new version is not supported")
        report = render([Changed("s.json", reason, Yes())], Policy("none", "fail"))
        assert "\\#\\/properties\\/\\*a\\*\\/uniqueItems in the new version" in report
