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


# Missed before, found by timing patterns that recheck labelled vulnerable.
@pytest.mark.parametrize(
    "pattern",
    [
        # a search retries from every position: the lead-in repeated
        r"<[^>]*>",
        r"(--.*)=(.*)",
        # quadratic, but only just above the noise at 16,384 characters
        r"^(a+)\1$",
    ],
)
def test_quadratic_patterns_found_by_the_benchmark_are_polynomial(pattern):
    assert safety(pattern).risk == "polynomial"


def test_an_attack_ends_with_a_character_that_makes_it_fail():
    # "!", NUL and a newline all let this match succeed; "$" or "#" make it fail.
    pattern = r"""^(?:(?:(\$[A-Za-z0-9:.]*\$)|(?:#[="'#,\$]|[^#$])*))+$"""
    assert safety(pattern).risk == "exponential"


def test_running_out_of_budget_is_not_an_all_clear():
    assert safety(r"(.*)a(.*)b(.*)c", budget=0.3).risk == "polynomial"
