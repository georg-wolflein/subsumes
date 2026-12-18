"""What a change does to a schema: which check is which, and what stands for each outcome.

What the library decides is tested in the crate. These tests hold only what the CLI adds.
"""

import json
from unittest.mock import patch

import pytest

from subsumes import Json, No, Unrepresentable, Yes, subsumes
from subsumes._cli.compare import (
    Added,
    Changed,
    Deleted,
    Invalid,
    Settings,
    Undecided,
    check,
    compare,
    read,
)

INTEGER: Json = {"type": "integer"}
NATURAL: Json = {"type": "integer", "minimum": 0}
TWO_OR_THREE: Json = {"type": "array", "items": {"enum": [2, 3]}}
UNIQUE: Json = {"type": "array", "items": {"enum": [1, 2]}, "uniqueItems": True}
DIGITS: Json = {"pattern": r"^\d+$"}
ASCII_DIGITS: Json = {"pattern": "^[0-9]+$"}


def text(schema: Json) -> bytes:
    return json.dumps(schema).encode()


class TestCheck:
    def test_backward_asks_whether_the_new_version_accepts_all_of_the_old(self) -> None:
        widened = check("backward", NATURAL, INTEGER, Settings())
        narrowed = check("backward", INTEGER, NATURAL, Settings())
        assert widened == Yes()
        assert narrowed == No(-1)

    def test_forward_asks_whether_the_old_version_accepts_all_of_the_new(self) -> None:
        widened = check("forward", NATURAL, INTEGER, Settings())
        narrowed = check("forward", INTEGER, NATURAL, Settings())
        assert widened == No(-1)
        assert narrowed == Yes()

    def test_an_example_may_be_none(self) -> None:
        nullable: Json = {"type": ["string", "null"]}
        outcome = check("backward", nullable, {"type": "string"}, Settings())
        assert outcome == No(None)

    def test_an_unsupported_construct_is_named_with_its_version(self) -> None:
        dropped = check("backward", UNIQUE, TWO_OR_THREE, Settings())
        added = check("forward", TWO_OR_THREE, UNIQUE, Settings())
        assert dropped == Undecided("#/uniqueItems in the old version is not supported")
        assert added == Undecided("#/uniqueItems in the new version is not supported")
        unique: Json = {"uniqueItems": True}
        assert check("forward", unique, {}, Settings()) == dropped
        assert check("backward", {}, unique, Settings()) == added

    def test_a_check_out_of_budget_is_undecided(self) -> None:
        outcome = check("backward", INTEGER, NATURAL, Settings(budget=0))
        assert outcome == Undecided("the check ran out of its budget")

    def test_a_difference_without_an_example_is_still_a_no(self) -> None:
        # Between two floats that are next to each other lies no number that a float holds.
        wide: Json = {
            "type": "number",
            "exclusiveMinimum": 1.0,
            "exclusiveMaximum": 1.0000000000000004,
        }
        narrow: Json = {"const": 1.0000000000000002}
        assert check("backward", wide, narrow, Settings()) == Unrepresentable()

    def test_a_pattern_is_read_in_the_dialect_of_the_settings(self) -> None:
        old, new = DIGITS, ASCII_DIGITS
        assert check("backward", old, new, Settings()) == Yes()
        rust = Settings(regex_dialect="rust")
        assert check("backward", old, new, rust) == No("٠")


class TestRead:
    def test_a_schema_is_read(self) -> None:
        assert read(b'{"type": "integer"}') == INTEGER

    def test_a_byte_order_mark_is_no_part_of_the_text(self) -> None:
        assert read(b"\xef\xbb\xbftrue") is True

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"\xff", "the file is not UTF-8"),
            (b"{", "the file is not JSON: "),
            (b"1", "the root value is neither an object nor a boolean"),
            (b'{"type": 1}', "#/type "),
            (b'{"$ref": "#/nowhere"}', "#/$ref refers to #/nowhere, which resolves to nothing"),
            (
                b'{"$schema": "http://json-schema.org/draft-07/schema#"}',
                "#/$schema declares the dialect http://json-schema.org/draft-07/schema#, and only "
                "draft 2020-12 is supported",
            ),
            (b'{"const": NaN}', "#/const is nan, which is not a JSON number"),
        ],
    )
    def test_what_is_no_schema_is_refused_with_the_reason(
        self, content: bytes, message: str
    ) -> None:
        entry = compare("s.json", b"true", content, Settings())
        assert isinstance(entry, Invalid)
        assert entry.message.startswith(message)
        assert "schema A" not in entry.message

    def test_a_schema_that_is_nested_deeper_than_the_library_reads_is_refused(self) -> None:
        content = b'{"const": ' + b"[" * 200 + b"]" * 200 + b"}"
        entry = compare("s.json", b"true", content, Settings())
        assert isinstance(entry, Invalid)
        assert entry.message.startswith("#/const/0/0/")
        assert entry.message.endswith(" is nested more than 127 deep")

    def test_text_that_python_cannot_read_for_its_depth_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def loads(text: str) -> Json:
            raise RecursionError

        monkeypatch.setattr(json, "loads", loads)
        with pytest.raises(ValueError, match="the file is nested too deep"):
            read(b"[[]]")


class TestCompare:
    def test_a_change_calls_the_library_once_per_direction(self) -> None:
        with patch("subsumes._cli.compare.subsumes", wraps=subsumes) as run:
            compare("s.json", text(INTEGER), text(NATURAL), Settings())
        assert [call.args for call in run.call_args_list] == [
            (NATURAL, INTEGER),
            (INTEGER, NATURAL),
        ]

    def test_key_order_alone_is_ignored(self) -> None:
        one = b'{"type": "integer", "minimum": 0}'
        other = b'{ "minimum": 0, "type": "integer" }'
        assert compare("s.json", one, other, Settings()) is None

    @pytest.mark.parametrize("value", [True, 1.0])
    def test_values_that_python_holds_for_equal_are_told_apart(self, value: Json) -> None:
        entry = compare("s.json", text({"const": 1}), text({"const": value}), Settings())
        assert isinstance(entry, Changed)

    def test_a_formatting_change_cannot_hide_an_invalid_schema(self) -> None:
        entry = compare("s.json", b'{"type":1}', b'{"type": 1}', Settings())
        assert isinstance(entry, Invalid)

    @pytest.mark.parametrize("old", [b"{", b'{"type":1}', b'{"const":NaN}'])
    def test_a_fault_in_the_old_version_cannot_hide_a_dangling_new_reference(
        self, old: bytes
    ) -> None:
        entry = compare("s.json", old, b'{"$ref":"#/missing"}', Settings(budget=0))
        assert entry == Invalid("s.json", "#/$ref refers to #/missing, which resolves to nothing")

    def test_a_property_name_that_mentions_the_side_survives_conversion_errors(self) -> None:
        new = b'{"properties":{"x in schema B":{"maximum":1e999}}}'
        entry = compare("s.json", b"true", new, Settings())
        assert entry == Invalid(
            "s.json", "#/properties/x%20in%20schema%20B/maximum is inf, which is not a JSON number"
        )

    def test_a_file_with_the_same_text_did_not_change(self) -> None:
        assert compare("s.json", text(INTEGER), text(INTEGER), Settings()) is None

    def test_a_file_with_the_same_schema_did_not_change(self) -> None:
        assert (
            compare("s.json", b'{"type":"integer"}', b'{ "type": "integer" }\r\n', Settings())
            is None
        )

    def test_a_changed_schema_is_asked_both_questions(self) -> None:
        entry = compare("s.json", old=text(INTEGER), new=text(NATURAL), settings=Settings())
        assert entry == Changed("s.json", backward=No(-1), forward=Yes())

    def test_outcomes_are_keyed_by_direction_in_report_order(self) -> None:
        outcomes = Changed("s.json", backward=No(-1), forward=Yes()).outcomes()
        assert list(outcomes) == ["backward", "forward"]
        assert outcomes["backward"] == No(-1)
        assert outcomes["forward"] == Yes()

    def test_a_change_that_no_instance_shows_is_still_a_change(self) -> None:
        described: Json = {"type": "integer", "description": "A whole number."}
        entry = compare("s.json", old=text(INTEGER), new=text(described), settings=Settings())
        assert entry == Changed("s.json", backward=Yes(), forward=Yes())

    def test_a_file_on_one_side_only_is_added_or_deleted(self) -> None:
        assert compare("s.json", None, text(INTEGER), Settings()) == Added("s.json")
        assert compare("s.json", text(INTEGER), None, Settings()) == Deleted("s.json")
        assert compare("s.json", None, None, Settings()) is None

    def test_an_added_file_is_not_read(self) -> None:
        assert compare("s.json", None, b"no schema", Settings()) == Added("s.json")

    def test_a_new_version_that_is_no_schema_is_invalid(self) -> None:
        entry = compare("s.json", old=text(INTEGER), new=b"1", settings=Settings())
        assert entry == Invalid("s.json", "the root value is neither an object nor a boolean")

    def test_an_old_version_that_is_no_schema_leaves_both_questions_open(self) -> None:
        entry = compare("s.json", old=b"1", new=text(INTEGER), settings=Settings())
        reason = "the old version is no schema (the root value is neither an object nor a boolean)"
        assert entry == Changed("s.json", Undecided(reason), Undecided(reason))
