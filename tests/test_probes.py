import re

import pytest

from regexbench.probes import members, probes, pumps

PLAIN = [
    r"[0-9]{3}-[0-9]{4}",
    r"(ab)+c?",
    r"colou?r|grey",
    r"[^a-z]x{2,3}",
    r"\w+@\w+\.com",
    r"(?i)hello",
    r"a{,3}b",
]


@pytest.mark.parametrize("pattern", PLAIN)
def test_members_of_a_plain_pattern_all_match_it(pattern):
    found = members(pattern)
    assert found
    assert all(re.fullmatch(pattern, text) for text in found)


def test_probes_are_shortest_first_and_the_same_every_run():
    first = probes([r"\d+-[a-f]+"])
    assert first == probes([r"\d+-[a-f]+"])
    assert first == sorted(first, key=lambda s: (len(s), s))


def test_probes_include_the_examples_given():
    assert "needle" in probes([r"a+"], ["needle"])


def test_ascii_leaves_out_non_ascii_strings():
    assert any(not text.isascii() for text in probes([r"\d"]))
    assert all(text.isascii() for text in probes([r"\d"], ascii=True))


def test_a_pattern_python_cannot_parse_still_gets_its_examples_tried():
    assert "[[:alpha:]]x" not in probes([r"[[:alpha:]"])
    assert "abc" in probes([r"[[:alpha:]"], ["abc"])


def test_pumps_name_the_text_before_each_repeat_and_its_body():
    assert ("x", "a") in pumps(r"x(a|aa)+y")
