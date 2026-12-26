# 2026-12-20: regexbench 0.5 runs real engines and implements no regex semantics

## Context

regexbench 0.4 decides equivalence with its own parser and automata, about 3,200 lines that reimplement CPython's `re`.
Every audit round found more confident wrong answers, coverage of Re(gEx|DoS)Eval references stopped at 86.6%, and inline flags such as `(?i)` are still refused.
regexeval-2026, the one study built on it, found that the metrics which run patterns on strings held up and the metric which compared against a reference answer did not.
The structural ReDoS screen reports `^(a|aa)+$` as safe.

Plicara's purpose is small tools that make developing with agents easier, and this one has to stay cheap to maintain and easy to change.
Python's `re` is also only one engine: BigQuery, DuckDB, Go and ClickHouse use RE2, PostgreSQL uses Henry Spencer's engine, and JavaScript and PCRE2 differ again.
The LinguaFranca study found that about 15% of a 537,806-regex corpus behaved differently across languages.

## Decision

Every verdict comes from running a real regex engine.
regexbench generates strings, runs engines on them in a child process with a timeout, and reports what happened.
It writes no regex semantics of its own, so a bug in it can miss a difference but cannot invent one.

The tool is three commands, each with `--json` output and exit codes an agent can branch on.

- `check PATTERN` runs a pattern against strings it must match and strings it must reject.
- `compare A B` reports the shortest strings on which two sides disagree, and which side matched each, or "no difference found" with the number of strings tried; it never reports "equivalent".
- `safety PATTERN` times the pattern on attack strings of growing length and reports how the time grows: linear, polynomial, exponential, or timed out.

Each side of a comparison is a pattern plus an engine, written `PATTERN@ENGINE`.
Two patterns on one engine is a refactor check.
One pattern on two engines is a portability check.
A translated pattern against its original is a translation check.

An engine is a small adapter that compiles a pattern and matches a batch of strings.
Python's `re` ships in the core with no dependencies.
Other engines are optional extras added one at a time when needed: RE2 through `google-re2` first, since it covers BigQuery and DuckDB; then PCRE2, the third-party `regex` module and JavaScript through Node.
Database engines such as PostgreSQL and MySQL are deferred because they need a running server.

Strings come from the user's own examples plus a short walker over the parse tree from Python's own parser, `re._parser`.
The walker produces matching strings and near misses: repeat counts at and around their bounds, class edges, one non-ASCII character per shorthand class, single-character edits, and a trailing newline.
For a pattern Python cannot parse, the walker falls back to edits of the examples.
`--ascii` leaves out non-ASCII strings, for callers who do not care that `\d` matches `٣`.
Hypothesis's `from_regex` was considered and not used: it adds a runtime dependency, its sampling API is meant for tests, and witnesses should come out shortest first and the same on every run.

Regex translation is out of scope.
Existing tools translate between flavors, among them regex-translator, php-regex/regex-transpiler, oniguruma-to-es and Pomsky.
regexbench checks a translation by comparing it with the original, each on its own engine.

## Removed

`_parse.py`, `_automata.py`, `_syntax.py`, `equivalence.py`, `agreement.py`, the structural ReDoS pass, `harness.py`, pass@k, the benchmark loaders, and the dk.brics dialect.
The task-file loader and the real-world pattern corpus in `tests/data/` stay.
regexbench 0.4.1 stays on PyPI, and regexeval-2026 is pinned to it, so the study still reproduces.

## Validation before deletion

Run the new `compare` across the corpus in `tests/data/`, using the old engine as the referee one last time.
Report how many of the differences the old engine proved the new one also finds.
Look into every difference the new one reports where the old one said equivalent: the string is real, so either the old engine was wrong or the engines disagree.
Record both numbers in the pull request, then delete the old engine.

## Order of work

1. Engine adapter, string walker and `compare` on Python's `re`, plus the validation above.
2. `check` and `safety` on the adapter, deletion of the old modules, a rewritten README and an agent skill, released as 0.5.0.
3. The RE2 extra, then other engines only when a real use asks for one.

## Consequences

regexbench can no longer prove that two patterns are equivalent, and it can no longer score the KB13 and NL-RX corpora.
The public API breaks, hence 0.5.0.
Source should stay under about 1,000 lines.
`re._parser` is private and was renamed from `sre_parse` in Python 3.11; one adapter module isolates it, and CI on every supported Python catches the next change.
Not planned: a translator, a decision model, a benchmark harness, or database engines.
