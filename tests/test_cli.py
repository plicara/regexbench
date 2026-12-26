import json

from regexbench.cli import main


def run(capsys, *argv):
    code = main(list(argv))
    return code, capsys.readouterr()


def test_check_exits_zero_when_every_string_is_right(capsys):
    code, out = run(capsys, "check", r"^\d{3}$", "-m", "123", "-r", "12")
    assert code == 0
    assert out.out.strip() == "2/2 correct (fullmatch)"


def test_check_exits_one_and_names_the_failure(capsys):
    code, out = run(capsys, "check", r"\d+", "-r", "3", "--json")
    assert code == 1
    data = json.loads(out.out)
    assert data["failures"] == [{"text": "3", "expected": "reject", "got": "match"}]


def test_check_reads_an_examples_file(capsys, tmp_path):
    examples = tmp_path / "examples.json"
    examples.write_text(json.dumps({"match": ["ab"], "reject": ["b"]}))
    code, _ = run(capsys, "check", "a+b", "--examples", str(examples))
    assert code == 0


def test_compare_exits_one_on_a_difference_and_zero_with_ascii(capsys):
    code, out = run(capsys, "compare", r"\d+", "[0-9]+", "--json")
    assert code == 1
    assert json.loads(out.out)["differences"][0] == {"text": "\u0663", "matched_by": "a"}
    code, _ = run(capsys, "compare", r"\d+", "[0-9]+", "--ascii")
    assert code == 0


def test_safety_exits_one_on_a_pattern_that_hangs(capsys):
    code, out = run(capsys, "safety", r"^(a|aa)+$", "--json")
    assert code == 1
    assert json.loads(out.out)["risk"] == "exponential"


def test_a_pattern_that_does_not_compile_exits_two(capsys):
    code, out = run(capsys, "compare", "x", "a(")
    assert code == 2
    assert "pattern b" in out.err


def test_an_unknown_engine_exits_two(capsys):
    code, out = run(capsys, "check", "a", "-m", "a", "--engine", "nope", "--json")
    assert code == 2
    assert "unknown engine" in json.loads(out.out)["error"]


def test_engines_lists_python_as_installed(capsys):
    code, out = run(capsys, "engines", "--json")
    assert code == 0
    rows = {row["name"]: row for row in json.loads(out.out)["engines"]}
    assert rows["python"]["installed"] is True


def test_compare_json_names_both_sides_and_counts_what_it_left_out(capsys):
    code, out = run(capsys, "compare", r"\d+", "[0-9]+", "--ascii", "--limit", "1", "--json")
    data = json.loads(out.out)
    assert code == 0
    assert data["a"] == {"pattern": r"\d+", "engine": "python"}
    assert data["b"] == {"pattern": "[0-9]+", "engine": "python"}
    assert data["mode"] == "fullmatch"
    assert data["skipped"] > 0
    code, out = run(capsys, "compare", r"\d+", "[0-9]+", "--limit", "1")
    assert "showing the shortest 1" in out.out


def test_safety_names_the_mode_it_tested(capsys):
    code, out = run(capsys, "safety", "a+", "--fullmatch")
    assert code == 0
    assert out.out.startswith("linear (fullmatch)")
