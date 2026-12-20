import pytest

from regexbench import PatternError, check, compare, run, safety

pytest.importorskip("re2")


def test_re2_runs_a_check():
    assert check(r"^\d{3}$", match=["123"], reject=["12"], engine="re2").ok


def test_shorthand_classes_are_ascii_in_re2_and_unicode_in_python():
    result = compare(r"\d+", r"\d+", engine="python", engine_b="re2")
    assert result.differences[0].text == "\u0663"
    assert result.differences[0].matched_by == "a"


def test_python_dollar_matches_before_a_trailing_newline_and_re2_does_not():
    result = compare(r"a$", r"a$", engine="python", engine_b="re2", mode="search")
    assert [d.text for d in result.differences] == ["a\n"]


def test_a_pattern_re2_cannot_compile_is_a_readable_error():
    with pytest.raises(PatternError, match=r"pattern .* in re2: invalid escape sequence"):
        compare(r"(a)\1", r"(a)\1", engine="python", engine_b="re2")


def test_a_pattern_that_hangs_python_is_linear_in_re2():
    assert safety(r"^(a|aa)+$", engine="re2").ok


def test_a_text_re2_cannot_take_fails_alone():
    outcomes = run("a", ["\ud800", "a"], engine="re2")
    assert outcomes[0].matched is None and "UnicodeEncodeError" in outcomes[0].error
    assert outcomes[1].matched is True
    result = check("a", match=["\ud800", "a"], engine="re2")
    assert result.summary().splitlines()[1].startswith("'\\ud800' could not be matched")
