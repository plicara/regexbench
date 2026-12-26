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
    (r"(?:ab)+", r"ab(?:ab)*"),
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
    assert not compare(r"a", r".*a.*", mode="search", match_only=True).different


@pytest.mark.parametrize(
    "a, b, says",
    [
        (r"a.*b", r"a.*?b", "matches 'a"),
        (r"cat|category", r"category|cat", "cat|category matches 'cat', category|cat matches"),
        (r"(\d+)-(\d+)", r"(\d)+-(\d+)", "group 1 is"),
        (r"a*", r"a*(?=b)|$", None),
        # an ending of several characters has to come twice for these to differ
        (r"<title>(.*?)</title>", r"<title>(.*)</title>", "matches '<title>"),
        (r"/\*.*?\*/", r"/\*.*\*/", None),
    ],
)
def test_patterns_that_match_the_same_strings_but_extract_different_text(a, b, says):
    result = compare(a, b, mode="search")
    first = result.differences[0]
    x, y = re.search(a, first.text), re.search(b, first.text)
    assert (first.a.start, first.a.text, first.a.groups) == (x.start(), x[0], x.groups())
    assert (first.b.start, first.b.text, first.b.groups) == (y.start(), y[0], y.groups())
    assert says is None or says in result.summary(a, b)
    assert not compare(a, b, mode="search", match_only=True).different


def test_strings_only_one_pattern_matches_come_before_different_extractions():
    result = compare(r"a.*b", r"a.*?b?", mode="search", limit=999)
    kinds = [d.matched_by for d in result.differences]
    assert kinds == sorted(kinds, key="both".__eq__) and len(set(kinds)) > 1


def test_different_group_counts_are_mentioned_not_reported_as_a_difference():
    result = compare(r"(\d+)-(\d+)", r"(\d+)-\d+")
    assert not result.different
    assert result.groups == (2, 1)
    assert "groups were not compared" in result.summary()


def test_compare_stops_after_a_few_strings_hang():
    hang = ["a" * n + "!" for n in range(40, 50)]
    result = compare(r"^(a|aa)+$", r"^(a|aa)+$", examples=hang, timeout=0.1)
    assert result.timeouts == hang[:5]
    assert result.untried > 0
    assert result.inconclusive
    assert "no difference found" not in result.summary()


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
            x, y = re.fullmatch(pattern, diff.text), re.fullmatch(other, diff.text)
            if diff.matched_by == "both":
                assert (x[0], x.groups()) != (y[0], y.groups())
            else:
                assert (x is None) != (y is None)
                assert diff.matched_by == ("a" if x else "b")
            checked += 1
    assert checked > 100


def test_a_trailing_newline_difference_survives_the_probe_budget():
    # Two long patterns used to fill the budget with short edits, dropping seed + "\n".
    a, b = r"^\w+@\w+\.com$", r"^[A-Za-z0-9_]+@[A-Za-z0-9_]+\.com\Z"
    result = compare(a, b, mode="search", ascii=True)
    assert any(d.text.endswith("\n") and d.matched_by == "a" for d in result.differences)


# Each case below is a difference compare missed, or lost while its probes were
# tuned, found by searching
# corpus pattern pairs with Hypothesis and with every short string.
@pytest.mark.parametrize(
    ("a", "b"),
    [
        # the shortest member: every optional part absent
        (r"<\s*?[^>]+\s*?>", r"<\s*?[^>]*\s*?>"),
        (r"\$[0-9]?[0-9]?[0-9]?((\,[0-9][0-9][0-9])*)?(\.[0-9][0-9])?$",
         r"\$[0-9][0-9]?[0-9]?((\,[0-9][0-9][0-9])*)?(\.[0-9][0-9])?$"),
        # text that satisfies several lookaheads at once
        (r"^(?=.*\d)(?=.*[a-z])(?=.*[A-Z])(?=.*[^a-zA-Z0-9]).{8,20}$",
         r"^(?=.*\d)(?=.*[a-z])(?=.*[A-Z])(?=.*[a-zA-Z0-9]).{8,20}$"),
        (r"(?!(?!:)).+", r"(?!(?!:))\.+"),
        # a backreference that follows its group's other options
        (r"^(([fc0369])\2){3}$", r"^(([fc039])\2){3}$"),
        (r"^#?(([fFcC0369])\2){3}$", r"(?i)^#?(([fFcC0369])\2){3}$"),
        # a bounded rewrite of an unbounded repeat
        (r"[\+]{0,1}(\d{10,13}|[\(][\+]{0,1}\d{2,}[\13)]*\d{5,13}|\d{2,6}[\-]{1}\d{2,13}[\-]*\d{3,13})",
         r"[\+]{0,1}(\d{10,13}|[\(][\+]{0,1}\d{2,9}[\13)]*\d{5,13}|\d{2,6}[\-]{1}\d{2,13}[\-]*\d{3,13})"),
        # a difference behind the second branch of an alternation
        (r"/(^|[^'\"])(https?:\/\/twitter\.com\/(?:#!\/)?(\w+)\/status(?:es)?\/(\d+))/",
         r"/(^|[^'\"])(https?:\/\/twitter\.com\/(?:#!\/)?([a-zA-Z0-9_]+)\/status(?:es)?\/(\d+))/"),
        # a class tries the characters the patterns are written with
        (r"""name\s*=\s*['"]([^'"]+)['"]""", r"""name\s*=\s*['"]([^']+)['"]"""),
        (r"[!$][A-Z]{2}VD[MO][^*!$]*\*[0-9A-Fa-f]{2}", r"[!$][A-Z]{2}VD[MO][^*!]*\*[0-9A-Fa-f]{2}"),
        # [^ ] parses to one negated character, which tries more than one
        (r".*Using ([^\s]+) as checkpoint file$", r".*Using ([^ ]+) as checkpoint file$"),
        # the characters just inside a range's ends
        (r"url=([\w\d\:/\\\?\.=-_]+)", r"url=([\w\d\:/\\\?\.=_]+)"),
        # a range's middle is still swapped in when another class has many outsiders
        (r" *(,|\.) *([^ 0-9])", r" *(,|\.) *([^ 09])"),
        # Unicode case folding: dotless i, dotted capital I
        (r"[^ a-zA-Z0-9\-]", r"(?i)[^ a-zA-Z0-9\-]"),
        (r'([\\"]|[^\ -~])', r'(?i)([\\"]|[^\ -~])'),
        # . under (?s) tries a newline
        (r'(?s)<div[^>]+class="col-inner"[^>]*?>.*?<a[^>]+href="([^"]+)"',
         r'(?s)<div[^>]+class="col-inner"[^>]*?>[^\n]*?<a[^>]+href="([^"]+)"'),
    ],
)
def test_differences_found_by_the_oracle_are_found(a, b):
    result = compare(a, b)
    assert result.different
    for difference in result.differences:
        side = a if difference.matched_by == "a" else b
        other = b if side is a else a
        assert re.fullmatch(side, difference.text) and not re.fullmatch(other, difference.text)
