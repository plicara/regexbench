import pytest

from regexbench.engines import EngineUnavailable, Match, PatternError, run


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


def test_max_timeouts_leaves_out_every_later_text():
    outcomes = run(r"(a+)+$", ["a" * 40 + "!", "aa"], timeout=0.3, max_timeouts=1)
    assert [o.matched for o in outcomes] == [None, None]
    assert [o.ran for o in outcomes] == [True, False]


def test_starting_the_child_does_not_count_against_the_timeout():
    # Starting Python takes longer than this; matching one digit does not.
    assert run(r"\d", ["1"], timeout=0.02)[0].matched is True


def test_detail_says_what_matched():
    match = run(r"(b)(c)?", ["ab"], mode="search", detail=True)[0].match
    assert match == Match(1, "b", ("b", None))


def test_a_json_module_in_the_current_folder_is_not_run(tmp_path, monkeypatch):
    (tmp_path / "json.py").write_text("raise SystemExit('imported')")
    monkeypatch.chdir(tmp_path)
    assert run("a", ["a"])[0].matched is True


def test_an_unknown_engine_is_refused_by_name():
    with pytest.raises(EngineUnavailable, match="unknown engine"):
        run("a", ["a"], engine="perl")


def test_a_mode_other_than_fullmatch_or_search_is_refused():
    with pytest.raises(ValueError):
        run("a", ["a"], mode="match")
