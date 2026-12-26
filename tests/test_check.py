import pytest

from regexbench import check


def test_every_string_right_passes():
    result = check(r"^\d{3}-\d{4}$", match=["555-1234"], reject=["5551234", "abc-defg"])
    assert result.ok
    assert result.summary() == "3/3 correct (fullmatch)"


def test_a_wrong_string_is_named_with_its_direction():
    result = check(r"\d+", match=["12", "x"], reject=["3"])
    assert not result.ok
    lines = result.summary().splitlines()
    assert lines[0] == "1/3 correct (fullmatch)"
    assert "'x' was rejected but should have matched" in lines
    assert "'3' was matched but should have been rejected" in lines


def test_a_string_that_hangs_counts_as_a_failure():
    result = check(r"(a+)+$", reject=["a" * 40 + "!"], timeout=0.3)
    assert result.failures[0].got is None
    assert "timed out" in result.summary()


def test_search_mode_accepts_a_match_anywhere():
    assert check(r"\d", match=["a1b"], mode="search").ok
    assert not check(r"\d", match=["a1b"]).ok


def test_checking_nothing_is_an_error_not_a_pass():
    with pytest.raises(ValueError, match="nothing to check"):
        check(r"\d+")
