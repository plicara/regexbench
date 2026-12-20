import pytest

from regexbench.engines import EngineUnavailable, PatternError, run


def test_each_text_gets_a_result_in_order():
    outcomes = run(r"\d+", ["123", "abc", ""])
    assert [o.matched for o in outcomes] == [True, False, False]


def test_search_mode_finds_a_match_anywhere():
    assert run("b", ["abc"], mode="search")[0].matched is True
    assert run("b", ["abc"], mode="fullmatch")[0].matched is False


def test_a_pattern_that_does_not_compile_raises_even_with_no_texts():
    with pytest.raises(PatternError):
        run("a(", [])


def test_a_text_that_hangs_times_out_and_the_rest_still_run():
    outcomes = run(r"(a+)+$", ["a" * 40 + "!", "aa"], timeout=0.3)
    assert outcomes[0].matched is None
    assert outcomes[1].matched is True


def test_stop_at_timeout_leaves_every_later_text_unanswered():
    outcomes = run(r"(a+)+$", ["a" * 40 + "!", "aa"], timeout=0.3, stop_at_timeout=True)
    assert [o.matched for o in outcomes] == [None, None]


def test_an_unknown_engine_is_refused_by_name():
    with pytest.raises(EngineUnavailable, match="unknown engine"):
        run("a", ["a"], engine="perl")


def test_a_mode_other_than_fullmatch_or_search_is_refused():
    with pytest.raises(ValueError):
        run("a", ["a"], mode="match")
