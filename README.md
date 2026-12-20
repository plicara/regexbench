# regexbench

A small tool that runs real regex engines on your pattern and reports what they did.

It does three things:

1. **Check:** does this pattern match the strings it should, and reject the ones it shouldn't?
2. **Compare:** do two patterns, or one pattern in two engines, give different results, and on which strings?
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

```
3/3 correct
```

When one fails, it says which string and in which direction:

```
1/2 correct
'3' was matched but should have been rejected
```

The strings can also come from a file: `--examples examples.json`, where the file looks like `{"match": [...], "reject": [...]}`.

**Use it for:** an agent writes a regex and needs a quick pass or fail against the examples it was given.

**Limit:** it's only as good as your examples. Passing them all doesn't mean the pattern is right in general.

## Compare: do two patterns behave differently?

You give two patterns.
regexbench makes test strings, some that should match and some that nearly match, runs both patterns on them, and shows you the shortest strings where they disagree.

```bash
regexbench compare '\d+' '[0-9]+'
```

```
different on 5 strings:
  '٣'  matched by \d+ only
  ...
```

`٣` is the Arabic-Indic digit three. Python's `\d` matches it and `[0-9]` doesn't.

If they agree on everything it tried, it says so plainly:

```
no difference found (73 strings tried)
```

The same command covers three jobs:

- **Rewrite:** an agent simplified a pattern in your code. Did the behaviour change?
- **Moving to another engine:** `regexbench compare 'P' 'P' --engine python --engine-b re2`. Will this Python regex behave the same in BigQuery?
- **Translation:** you converted a pattern to another regex flavor with some other tool. Does the result do what the original did?

`--ascii` skips strings with characters like `٣`, for when those don't matter to you.
`--examples FILE` adds your own strings to the ones it generates.

**Limit:** "no difference found" is not proof. It means none showed up in the strings it tried.

## Safety: can the pattern hang?

Some patterns get dramatically slower as the input grows.
That's called ReDoS, and one bad input can freeze a server.
This command builds inputs designed to trigger it, makes them longer and longer, and watches how the time grows.

```bash
regexbench safety '^(a|aa)+$'
```

```
exponential: 0.000208s at 16 chars, 0.449s at 32 chars, timed out at 64 chars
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
It also depends on the engine: the same pattern can be dangerous in Python and harmless in RE2, which is built so it can't blow up like this.

## Shared by all three

- Patterns run in a separate process with a timeout, so a pattern that hangs can't freeze the tool.
- `--json` prints output an agent can read.
- Exit code `0` means nothing is wrong, `1` means something was found (a wrong string, a difference, a slow pattern), and `2` means the command couldn't run (a pattern that doesn't compile, an engine that isn't installed). They work in scripts and CI.
- `--search` matches anywhere in the string, like `re.search`. The default for check and compare is the whole string, like `re.fullmatch`.
- `--timeout` sets the seconds allowed per string (default 1).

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
different on 5 strings:
  'É'  matched by python only
  ...
```

RE2's `\w` and `\d` are ASCII only, and so is BigQuery's. Python's `$` also matches just before a trailing newline, and RE2's doesn't.
A pattern RE2 can't run at all, such as one with a backreference like `(a)\1`, is reported as an error with RE2's own message.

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
`compare` also takes `engine_b=`, `examples=`, `ascii=` and `limit=`.

## Using it from an agent

Give the agent these rules:

- After writing a regex, run `regexbench check PATTERN -m GOOD -r BAD --json` with the examples you were given. Fix the pattern until the exit code is 0.
- After changing an existing regex, run `regexbench compare OLD NEW --json`. If it reports differences, decide whether each one is intended, and say so.
- Before a regex runs on input from users, run `regexbench safety PATTERN --json`. Treat `polynomial` or `exponential` as a bug unless the input size is bounded.
- When a regex moves to another system, compare it in both engines with `--engine` and `--engine-b`.

## How it works

The strings come from your examples plus a short walk over the pattern's parse tree, using Python's own regex parser.
The walk produces strings the pattern should match and near misses: repeat counts around their limits, the edges of character classes, characters like `é` and `٣`, one-character edits, and a trailing newline.
Nothing in regexbench decides whether a string matches; the engines do.
So a gap in the walk can only mean a difference goes unseen, never that a wrong one is reported.

For a pattern Python's parser can't read, only your examples and small edits of them are tried, so pass `--examples` in that case.

## Status

0.x: the API may still change.
Version 0.4.1, the earlier design that proved equivalence with its own automata and scored benchmark corpora, stays on PyPI.

Changes are listed in [CHANGELOG.md](CHANGELOG.md). Apache-2.0.

## Working in this repository

Project metadata and research context live in [.plicara/README.md](.plicara/README.md); agent constraints live in [AGENTS.md](AGENTS.md). Use `make setup` and `make check` for the default local environment and verification. Expensive experiments, model downloads, and publication are separate explicit steps. Project status is authoritative in `.plicara/project.yaml`; no central board update is required.
