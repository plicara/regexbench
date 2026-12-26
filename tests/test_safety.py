import pytest

from regexbench import safety


@pytest.mark.parametrize("pattern", [r"^(a|aa)+$", r"(a+)+b", r"(\w+\s?)+$"])
def test_textbook_exponential_patterns_are_caught(pattern):
    result = safety(pattern)
    assert result.risk == "exponential"
    assert result.attack


def test_a_quadratic_pattern_is_polynomial():
    assert safety(r"a*a*b").risk == "polynomial"


@pytest.mark.parametrize("pattern", [r"^\d{3}-\d{4}$", r"\d+", r"colou?r"])
def test_well_behaved_patterns_are_linear(pattern):
    result = safety(pattern)
    assert result.ok
    assert result.attack is None


def test_fullmatch_can_be_safe_where_search_is_not():
    # [a-z]+@ is quadratic when retried at every start position.
    assert safety(r"[a-z]+@", mode="fullmatch").ok
