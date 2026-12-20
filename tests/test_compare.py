import json
import re
from pathlib import Path

import pytest

from regexbench.compare import Difference, compare

DIFFERENT = [
    (r"\d+", r"[0-9]+", "\u0663", "a"),
    (r"a+", r"a*", "", "b"),
    (r"^\d{9}[\d|X]$", r"^\d{9}[\dX]$", "000000000|", "a"),  # a pipe inside a class
    (r"^\w+$", r"[A-Za-z0-9_]+", None, "a"),
    (r"[a-z]+@[a-z]+\.com", r"[a-z]+@[a-z]+.com", None, "b"),
]

SAME = [
    (r"(ab)+", r"ab(ab)*"),
    (r"[0-9]+", r"[0-9][0-9]*"),
    (r"(?i)abc", r"[aA][bB][cC]"),
    (r"colou?r", r"colo(u)?r"),
    (r"(?=a)ab", r"ab"),
]


@pytest.mark.parametrize("a, b, text, side", DIFFERENT)
def test_a_known_difference_is_found_and_attributed(a, b, text, side):
    result = compare(a, b)
    assert result.different
    first = result.differences[0]
    assert first.matched_by == side
    if text is not None:
        assert first.text == text


@pytest.mark.parametrize("a, b", SAME)
def test_patterns_with_the_same_behaviour_show_no_difference(a, b):
    result = compare(a, b)
    assert not result.different
    assert result.tried > 0


def test_ascii_hides_differences_only_on_non_ascii_text():
    assert not compare(r"\d+", r"[0-9]+", ascii=True).different


def test_an_example_can_reveal_what_generated_strings_miss():
    result = compare(r"[a-z]+", r"(?!secret$)[a-z]+", examples=["secret"])
    assert Difference("secret", "a") in result.differences


def test_search_mode_compares_matches_anywhere_in_the_text():
    assert compare(r"a", r".*a.*").different
    assert not compare(r"a", r".*a.*", mode="search").different


def test_a_text_that_times_out_is_reported_not_counted():
    result = compare(r"(a+)+$", r"a+$", examples=["a" * 40 + "!"], timeout=0.3)
    assert "a" * 40 + "!" in result.timeouts


def _corpus():
    path = Path(__file__).parent / "data" / "real_world_patterns.txt"
    patterns = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    compiled = []
    for pattern in patterns:
        try:
            re.compile(pattern)
        except re.error:
            continue
        compiled.append(pattern)
    return compiled


def test_every_difference_on_real_world_patterns_is_confirmed_by_re():
    # Each corpus pattern against a copy with its first + turned into *.
    checked = 0
    for pattern in _corpus():
        if "+" not in pattern:
            continue
        other = pattern.replace("+", "*", 1)
        try:
            re.compile(other)
        except re.error:
            continue
        for diff in compare(pattern, other, timeout=0.3).differences:
            matched_a = re.fullmatch(pattern, diff.text) is not None
            matched_b = re.fullmatch(other, diff.text) is not None
            assert matched_a != matched_b
            assert diff.matched_by == ("a" if matched_a else "b")
            checked += 1
    assert checked > 100


def test_a_trailing_newline_difference_survives_the_probe_budget():
    # Two long patterns used to fill the budget with short edits, dropping seed + "\n".
    a, b = r"^\w+@\w+\.com$", r"^[A-Za-z0-9_]+@[A-Za-z0-9_]+\.com\Z"
    result = compare(a, b, mode="search", ascii=True)
    assert any(d.text.endswith("\n") and d.matched_by == "a" for d in result.differences)
