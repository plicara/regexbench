# regexbench

> **Status (2026-12-26): frozen.** Bug fixes only; no new features are planned. This README describes 0.5.0, which is not released yet: PyPI still has 0.4.1.

A small tool that runs real regex engines on your pattern and reports what they did.

It does three things:

1. **Check:** does this pattern match the strings it should, and reject the ones it shouldn't?
2. **Compare:** do two patterns, or one pattern in two engines, match different strings or extract different text, and where?
3. **Safety:** can this pattern hang?

Every answer comes from running a real engine, so any difference it reports is real.
It never claims two patterns are "the same". At most it says no difference was found across the strings it tried.

```bash
pip install regexbench
```

Python 3.10 or newer. No dependencies: Python's own `re` is the default engine.

## Check: does the pattern match what it should?

You give a pattern, strings it should match and strings it should reject.
It runs the pattern on each one and tells you which came out wrong.

```bash
regexbench check '^\d{3}-\d{4}$' --match 555-1234 --reject 5551234 --reject abc-defg
```

`-m` is short for `--match` and `-r` for `--reject`. Repeat them once per string.

By default the pattern must match the whole string, like `re.fullmatch`, so `^` and `$` are optional. Add `--search` if your code uses `re.search`, `re.findall` or `re.sub`: some bugs only show up then, such as Python's `$` accepting a trailing newline. For `re.match`, which only matches at the start, use `--search` and write the pattern as `\A(?:PATTERN)`.

```
3/3 correct (fullmatch)
```

When one fails, it says which string and in which direction:

```
1/2 correct (fullmatch)
'3' was matched but should have been rejected
```

The strings can also come from a file: `--examples examples.json`, where the file looks like `{"match": [...], "reject": [...]}`. A file is also the easy way to pass strings that are awkward to type in a shell, such as ones with newlines, `|` or non-ASCII characters.

**Use it for:** an agent writes a regex and needs a quick pass or fail against the examples it was given.

With no strings at all, it says so and exits with code 2.

**Limit:** it's only as good as your examples. Passing them all doesn't mean the pattern is right in general.

## Compare: do two patterns behave differently?

You give two patterns.
regexbench makes test strings, some that should match and some that nearly match, runs both patterns on them, and shows you short strings where they disagree.

```bash
regexbench compare '\d+' '[0-9]+'
```

```
different on 18 strings (fullmatch, 285 tried, showing 5):
  '٣'  matched by \d+ only
  '0٣'  matched by \d+ only
  ...
```

`٣` is the Arabic-Indic digit three. Python's `\d` matches it and `[0-9]` doesn't. It stands for every digit outside ASCII, such as fullwidth `１` from Japanese and Chinese keyboards: regexbench tries one such character per class, not all of them.

Two patterns can match the same strings and still pull out different text. compare reports that too:

```bash
regexbench compare 'a.*b' 'a.*?b' --search
```

```
different on 10 strings (search, 193 tried, showing 5):
  'abb'  a.*b matches 'abb', a.*?b matches 'ab'
  ...
```

It checks the matched text, where it starts and what each group captured. Strings that only one pattern matches always come first.
If the patterns have different numbers of groups, it can't tell which group stands for which, so it says that groups were not compared.
Add `--match-only` when all that counts is whether the pattern matches, as with BigQuery's `REGEXP_CONTAINS`.

If they agree on everything it tried, it says so plainly:

```bash
regexbench compare '[0-9][0-9]*' '[0-9]+'
```

```
no difference found (fullmatch, 440 strings tried)
```

The same command covers three jobs:

- **Rewrite:** an agent simplified a pattern in your code. Did the behaviour change?
- **Moving to another engine:** `regexbench compare 'P' 'P' --engine python --engine-b re2`. Will this Python regex behave the same in BigQuery?
- **Translation:** you converted a pattern to another regex flavor with some other tool. Does the result do what the original did?

`--limit N` shows up to N differences (default 5); the first line always gives the full count.
If a pattern hangs on five strings, compare stops there. If it had found nothing by then, it says `inconclusive` instead of "no difference found", and exits with code 2.
`--search` compares the way `re.search` and most SQL functions work. Use it when that is how the pattern will run: the default whole-string comparison never shows Python's `$` accepting a trailing newline, for example.
`--examples FILE` adds your own strings to the ones it generates. It takes the same file as check; for compare, `match` and `reject` are both just extra strings to try.

`--ascii` leaves out strings with characters like `٣`, for when your input is plain ASCII. It narrows what is tested; it does not make two patterns the same. The output says how many strings it left out:

```
no difference found (fullmatch, 229 strings tried, 56 non-ASCII skipped)
```

To make Python treat `\d` and `\w` as ASCII the way RE2 does, put `(?a)` at the very start of the Python pattern instead, before any `^`: `(?a)^\w+$`. RE2 rejects `(?a)`, so add it on the Python side only.

**Limit:** "no difference found" is not proof. It means none showed up in the strings it tried. Only the first match in each string is compared, and group names are not.

## Safety: can the pattern hang?

Some patterns get dramatically slower as the input grows.
That's called ReDoS, and one bad input can freeze a server.
This command builds inputs designed to trigger it, makes them longer and longer, and watches how the time grows.

```bash
regexbench safety '^(a|aa)+$'
```

```
exponential (search): 0.000208s at 16 chars, 0.449s at 32 chars, timed out at 64 chars
attack: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa' ... 'aaaaaaaaa!' (65 chars)
```

The answer is one of:

- **linear:** fine.
- **polynomial:** slow on big inputs, for example `a*a*b`.
- **exponential:** dangerous; a few dozen characters can take seconds or forever.

It shows the attack string, so you can reproduce it.
It tests `re.search` behaviour by default, because that's the worst case; `--fullmatch` tests whole-string matching instead.

**Use it for:** before an agent ships a pattern that will run on user input.

**Limit:** it's a screen, not a proof. If none of its attack strings causes trouble, it reports linear.
It builds attacks by reading the pattern as Python syntax. A pattern in another syntax, such as RE2's `(?<name>...)`, gets an error rather than an answer.
It also depends on the engine: the same pattern can be dangerous in Python and harmless in RE2, which is built so it can't blow up like this.

## Shared by all three

- Patterns run in a separate process with a timeout, so a pattern that hangs can't freeze the tool.
- `--json` prints output an agent can read.
- Exit code `0` means nothing is wrong, `1` means something was found (a wrong string, a difference, a slow pattern), and `2` means there is no answer (a pattern that doesn't compile, an engine that isn't installed, a compare that kept hanging). They work in scripts and CI.
- `--search` matches anywhere in the string, like `re.search`. The default for check and compare is the whole string, like `re.fullmatch`.
- `--timeout` sets the seconds allowed per string (default 1). Starting the process doesn't count.
- Put `--` before a pattern that starts with a dash: `regexbench safety -- '-x.*$'`.
- Counts and timings in the examples here are illustrative; yours will differ with the pattern, the engine and the machine.
- Quote patterns in single quotes so the shell leaves `\`, `$` and `|` alone. For a string with a newline, use `$'a\n'` in bash, or put it in an `--examples` file.

## JSON output

With `--json`, each command prints one JSON object, with non-ASCII characters written as `\u` escapes. The exit codes are the same.

`check`:

```json
{"ok": false, "mode": "fullmatch", "total": 2, "failures": [{"text": "3", "expected": "reject", "got": "match"}]}
```

`expected` is `"match"` or `"reject"`, what should have happened. `got` is what did: `"match"`, `"reject"`, `"timeout"` or `"error"` (the engine can't take that string).

`compare`:

```json
{"different": true, "a": {"pattern": "\\d+", "engine": "python"}, "b": {"pattern": "[0-9]+", "engine": "python"}, "mode": "fullmatch", "found": 18, "tried": 285, "skipped": 0, "differences": [{"text": "\u0663", "matched_by": "a"}], "groups": null, "timeouts": 0, "untried": 0, "inconclusive": false}
```

`matched_by` is `"a"` or `"b"` when only that side matched the string. It is `"both"` when they matched differently, and then `a` and `b` say what each one got:

```json
{"text": "abb", "matched_by": "both", "a": {"start": 0, "text": "abb", "groups": []}, "b": {"start": 0, "text": "ab", "groups": []}}
```

`found` counts every difference; `differences` holds up to `--limit` of them. `skipped` counts strings left out by `--ascii`. `groups` gives each side's number of groups when they differ, which means groups weren't compared. `untried` counts strings left out because a pattern kept hanging, and `inconclusive` is true when nothing was found but too little was compared to say so (exit code 2).

`safety`:

```json
{"risk": "exponential", "mode": "search", "attack": "aaaa…a!", "timings": [{"length": 16, "seconds": 0.000208}, {"length": 32, "seconds": 0.449}, {"length": 64, "seconds": null}]}
```

`timings` lists each input length tried and its seconds, with `null` for a timeout. When the risk is `linear`, `attack` is `null` and `timings` is empty, because no attack string slowed it down.

When the command can't run, the output is `{"error": "..."}` and the exit code is 2.

## Engines

```bash
regexbench engines
```

| Engine | What it is | Install |
| --- | --- | --- |
| `python` | Python's built-in `re` | included |
| `re2` | Google RE2, the engine behind BigQuery, DuckDB, Go and ClickHouse | `pip install 'regexbench[re2]'` |

For example, the same pattern in Python and in RE2:

```bash
regexbench compare '\w+' '\w+' --engine python --engine-b re2
```

```
different on 41 strings (fullmatch, 242 tried, showing 5):
  'É'  matched by python only
  ...
```

Things that often differ between them:

- RE2's `\d` and `\w` are ASCII only; Python's match other scripts' digits and letters too.
- RE2's `\s` is only tab, newline, form feed, carriage return and space; Python's also matches `\v`, `\x1c` to `\x1f`, `\x85` and Unicode spaces. compare tries only a few of these, one per string, so it can miss a difference that needs, say, a newline followed by `\x1c`.
- Python's `$` also matches just before a trailing newline; RE2's doesn't.
- RE2 has no backreferences (`\1`) or lookarounds; it rejects those patterns with its own message, and regexbench exits with code 2.
- RE2 writes end of text as `\z`; it rejects Python's `\Z`.
- Many SQL functions search rather than match the whole string: BigQuery's `REGEXP_CONTAINS` is a search, so compare with `--search --match-only` for it.
- `(?a)` before a Python pattern makes its `\d` and `\w` ASCII, like RE2's.

regexbench doesn't translate patterns between flavors.
Tools already do that, among them [regex-translator](https://www.npmjs.com/package/regex-translator), [php-regex/regex-transpiler](https://packagist.org/packages/php-regex/regex-transpiler), [oniguruma-to-es](https://www.npmjs.com/package/oniguruma-to-es) and [Pomsky](https://pomsky-lang.org/).
Use one of them, then use `compare` to check the result behaves like the original.

## From Python

```python
from regexbench import check, compare, safety

check(r"^\d{3}-\d{4}$", match=["555-1234"], reject=["5551234"]).ok   # True

result = compare(r"\d+", r"[0-9]+")
result.differences[0]   # Difference(text='٣', matched_by='a')

safety(r"^(a|aa)+$").risk   # 'exponential'
```

Each function takes `engine=`, `mode="fullmatch"` or `mode="search"`, and `timeout=`.
`compare` also takes `engine_b=`, `examples=`, `ascii=`, `match_only=` and `limit=`.

## Using it from an agent

Give the agent these rules:

- After writing a regex, run `regexbench check PATTERN -m GOOD -r BAD --json` with the examples you were given. Fix the pattern until the exit code is 0.
- After changing an existing regex, run `regexbench compare OLD NEW --json`, with `--search` if the code searches. If it reports differences, decide whether each one is intended, and say so.
- Before a regex runs on input from users, run `regexbench safety PATTERN --json`. Treat `polynomial` or `exponential` as a bug unless the input size is bounded.
- When a regex moves to another system, compare it in both engines with `--engine` and `--engine-b`.
- If the exit code is 2, there is no answer: read the message. Usually the pattern doesn't compile in that engine, so fix the pattern; if the engine isn't installed, install it or say you couldn't check. If compare is inconclusive, run safety on both patterns.
- "No difference found" and "linear" mean nothing turned up, not that the pattern is proven right. Say that when you report them.

## How it works

The strings come from your examples plus a short walk over the pattern's parse tree, using Python's own regex parser.
The walk produces strings the pattern should match and near misses: repeat counts around their limits, the edges of character classes, characters like `é` and `٣`, one-character edits, and a trailing newline.
Nothing in regexbench decides whether a string matches; the engines do.
So a gap in the walk can only mean a difference goes unseen, never that a wrong one is reported.

If Python's parser can read neither pattern, only your examples and small edits of them are tried, so `--examples` is required in that case.

## Status

0.x: the API may still change.
Version 0.4.1, the earlier design that proved equivalence with its own automata and scored benchmark corpora, stays on PyPI.

Changes are listed in [CHANGELOG.md](CHANGELOG.md). Apache-2.0.

## Developing regexbench

This section is for contributors; you don't need it to use the tool.


Project metadata and research context live in [.plicara/README.md](.plicara/README.md); agent constraints live in [AGENTS.md](AGENTS.md). Use `make setup` and `make check` for the default local environment and verification. Expensive experiments, model downloads, and publication are separate explicit steps. Project status is authoritative in `.plicara/project.yaml`; no central board update is required.
