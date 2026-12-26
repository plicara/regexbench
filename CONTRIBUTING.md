# Contributing

## Getting set up

```bash
git clone https://github.com/plicara/regexbench
cd regexbench
make setup
make check
```

`make check` runs the metadata check, the lockfile check, ruff and the tests, including the examples in docstrings.

## The rule that matters

regexbench implements no regex semantics. Engines decide whether a string matches; regexbench only chooses strings and reports what engines did.

That is what keeps every reported difference real. A change that has regexbench decide a match itself, or claim two patterns are equivalent, breaks it.

## Where things live

- `engines.py` runs a pattern in a killable child process. An engine is any module with `re`'s API.
- `probes.py` produces strings to try, from Python's own parse tree (`re._parser`, or `sre_parse` on 3.10). It is private and changes between Python versions, so keep every use of it in this file.
- `check.py`, `compare.py` and `safety.py` are the three commands; `cli.py` wraps them.

## Adding an engine

Add an `Engine` to `ENGINES` in `engines.py`, an optional dependency in `pyproject.toml`, a row in the README's engine table, and tests that skip when the engine is not installed. If the engine's module does not have `re`'s API, it needs a small shim, so check first whether someone actually needs it.

## When probes miss a difference

The strings come from a walk over the parse tree plus small edits. If `compare` misses a difference you can show, add the pair to `DIFFERENT` in `tests/test_compare.py` and make the walk produce the string. `tests/data/real_world_patterns.txt` holds 355 regexes people wrote, and `test_every_difference_on_real_world_patterns_is_confirmed_by_re` checks every difference found on them against `re` directly.

## Style

Plain, specific prose. Comments explain why, not what. Test names are sentences that state the claim. Line length is 100.
