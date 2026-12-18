"""Plain text and diagnostics for changes to a schema."""

from subsumes import No, Unrepresentable
from subsumes._cli.compare import (
    Added,
    Changed,
    Deleted,
    Invalid,
    Undecided,
)
from subsumes._cli.policy import Policy
from subsumes._cli.report import describe, findings

UNSUPPORTED = Undecided("#/uniqueItems in the old version is not supported")


class TestDescribe:
    def test_a_change_is_a_line_for_each_question_with_the_whole_example(self) -> None:
        long = "a" * 2000
        lines = describe(Changed("s.json", No(long), UNSUPPORTED))
        assert lines == [
            f's.json: backward (accepts everything it did): no (counterexample: "{long}")',
            "s.json: forward (accepts nothing new): not decided: "
            "#/uniqueItems in the old version is not supported",
        ]

    def test_null_is_distinct_from_an_unrepresentable_example(self) -> None:
        assert describe(Changed("s.json", No(None), Unrepresentable())) == [
            "s.json: backward (accepts everything it did): no (counterexample: null)",
            "s.json: forward (accepts nothing new): no, and no example can be given",
        ]

    def test_the_other_things_that_happen_to_a_file_are_a_line_each(self) -> None:
        assert describe(Added("s.json")) == ["s.json: new file, nothing to compare it with"]
        assert describe(Deleted("s.json")) == ["s.json: deleted"]
        assert describe(Invalid("s.json", "why")) == [
            "s.json: no schema that the library reads: why"
        ]


def test_descriptions_escape_line_breaks_in_paths_and_messages() -> None:
    assert describe(Invalid("a\r\nb", "bad\ninput")) == [
        r"a\r\nb: no schema that the library reads: bad\ninput"
    ]


def test_findings_only_describe_required_directions() -> None:
    entry = Changed("a.json", No(None), No(12345))
    assert findings(entry, Policy("full", "fail"), limit=4) == [
        ("fails", "The schema no longer accepts null"),
        ("fails", "The schema newly accepts 1234 …"),
    ]
    assert findings(entry, Policy("forward", "fail")) == [
        ("fails", "The schema newly accepts 12345")
    ]
    assert findings(Invalid("a.json", "bad input"), Policy("none", "fail")) == []
