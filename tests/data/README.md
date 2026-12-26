# Test data

## `real_world_patterns.txt`

355 regular expressions, one JSON-encoded string per line, sampled from the
three corpora in the LinguaFranca ESEC/FSE'19 artifact — regexes extracted from
PyPI packages, from Stack Overflow posts, and from regexlib.com.

> Davis, Michael IV, Coghlan, Servant and Lee, *Why Aren't Regular Expressions
> a Lingua Franca? An Empirical Study on the Re-use and Portability of Regular
> Expressions*, ESEC/FSE 2019.
> <https://github.com/VTLeeLab/LinguaFranca-FSE19> — MIT licensed.

This is the one place a third-party corpus is checked in, and it is a test fixture: no prompts, no answers, nothing to score.

`tests/test_compare.py` pairs each pattern with a small edit of itself and checks that every difference `compare` reports is one `re` confirms. A corpus nobody curated keeps meeting constructs nobody thought to write a test for.

The first ten lines are the patterns that exposed bugs in the 0.4 engine; the rest is a deterministic sample from each corpus. To try a larger set, download a corpus from the LinguaFranca artifact.
