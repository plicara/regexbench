# Testing compare and safety against independent checks (2026-12-20)

The agent smoke test showed the README and output work for an agent, but it was ten tasks written by the builder. This note measures how often compare and safety are actually right, on real patterns and against checks that don't share their code.

Corrected 2026-12-22 after a review: see "What this benchmark missed" below. The compare numbers in the first two tables count only whether a pattern matches, not what it extracts.

## How compare was checked

Pairs of patterns came from the LinguaFranca corpus of production regexes (VTLeeLab/linguafranca-fse19, `uniq-regexes-8.json`, patterns used in PyPI modules). Each pattern was paired with small edits of itself, the kind of change an agent makes: a dropped character, a changed quantifier, a class with one character less, a flag added. Every pair was then run three ways:

- compare itself, in fullmatch mode.
- Hypothesis, searching for a string the two patterns disagree on (strings generated from both patterns and plain random text, up to 1500 tries, 40 seconds per pair).
- Every string up to a few characters long over the patterns' own characters plus `aZ0_ \n!é٣` (at most 30,000 strings).

A pair "differs" if any of the three found a string the two patterns disagree on, checked with `re`. Recall is the share of those pairs compare caught. A false difference is a string compare reported that `re` doesn't confirm.

Three sets, each from patterns the earlier rounds never saw:

| Set | Patterns | Pairs | Pairs that differ | compare caught | False differences |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tuning (the checked-in 355), before | 355 | 1732 | 1136 | 1121 (98.7%) | 0 |
| Tuning, after both rounds of fixes | 355 | 1732 | 1147 | 1146 (99.9%) | 0 |
| Held-out, before fixes from it | 1000 | 2983 | 2197 | 2183 (99.4%) | 0 |
| Held-out, after | 1000 | 2983 | 2211 | 2205 (99.7%) | 0 |
| Fresh, never tuned on | 600 | 1792 | 1281 | 1281 (100%) | 0 |

The count of pairs that differ grows after fixes because compare is one of the three checks: a fixed compare finds differences the other two missed. In each set compare alone found 4 to 6 pairs neither Hypothesis nor the short-string search did.

compare's median time per pair was 0.09 seconds and the 95th percentile 0.2 seconds. One pattern with nested repeats, `^(\s+(,|:\s+)?|struct\s+)(\w+)\s*<((\s*(typename\s+)?\w+…)+)…$`, took about two minutes, before and after these changes: 98 of its strings hang until the 1-second limit.

## How compare was checked across engines

The held-out patterns that RE2 compiles were each compared with themselves, Python against RE2, in the same three ways: 1218 of them, after 11 that the Python 3.12 running the test rejected and 1 that ran past the time limit.

| Mode | Patterns that behave differently | compare caught | False differences |
| --- | ---: | ---: | ---: |
| search | 616 | 607 (98.5%) | 0 |
| fullmatch | 480 | 468 (97.5%) | 0 |

Most misses come from `\s`: Python's also matches `\v`, `\x1c` to `\x1f`, `\x85` and Unicode spaces, RE2's doesn't, and the difference shows only when two of them follow each other (a newline, then `\x1c`). The README now says so.

## What changed in compare

From the tuning set (earlier commits on this branch): probing from three bases (every part present, the shortest member, the last branch of each alternation), text that satisfies lookaheads spliced in, backreferences that follow their group, one repeat too few and too many, a long run for unbounded repeats, and single-character case flips.

From the held-out set: a class also tries the characters the two patterns are written with, so `[^'"]` against `[^']` tries `"`; `[^x]` (which Python parses to one negated character) tries more than one character; a range tries the characters just inside its ends; `.` tries a newline; `(?i)` patterns get `ı`, `İ`, `ſ` and the Kelvin sign, which Unicode case folding ties to ASCII letters.

One text an engine raises on (a lone surrogate in RE2) now fails on its own instead of failing the whole pattern.

## How safety was checked

recheck (the ReDoS checker, run as its native binary) labelled 2047 corpus patterns. Its automaton checker proved 1379 of them safe. It found an attack string for 467. Each of those attacks was timed in Python's `re` up to 16,384 characters, and an attack was confirmed if it took at least 0.1 seconds and grew faster than linearly: 293 were confirmed (287 polynomial, 6 exponential). The other 174 are recheck's JavaScript-semantics labels that Python doesn't reproduce at these lengths, and were left out.

| | Before | After |
| --- | ---: | ---: |
| Confirmed vulnerable, flagged | 220 of 293 (75%) | 271 of 293 (92.5%) |
| Exponential, flagged | 1 of 6 | 6 of 6 |
| Proven safe, flagged (false alarms) | 0 of 1379 | 0 of 1379 |
| Median time on a safe pattern | 0.29s | 0.30s |

## What changed in safety

- In search mode the text before a repeat and its body are also pumped together, since a search retries from every position: `<<<<…` for `<[^>]*>`. This was most of the misses.
- An attack ends with a character that makes it fail. The fixed endings `!`, NUL and newline let some patterns match, and then nothing backtracks; the pattern's own characters are now tried as endings too, keeping those that make a short attack fail. This was all five exponential misses.
- Attacks still growing at 16,384 characters go on to 131,072, and growth is judged on the last two doublings together rather than each, so one noisy reading near the threshold doesn't hide a quadratic such as `^(a+)\1$`.

## What this benchmark missed (added 2026-12-22)

compare looked only at whether each pattern matched, and so did the benchmark. In search mode on the 1793 fresh pairs, 409 looked the same that way, and 141 of those (34%) extracted different text (`a.*b` against `a.*?b`). compare now also compares the matched text, its position and its groups.

The oracle was changed to count those differences and run on 300 more patterns (892 pairs, seed 9002) that no fix had used:

| Mode | Pairs that differ | compare caught | False differences |
| --- | ---: | ---: | ---: |
| search | 753 | 749 (99.5%) | 0 |
| fullmatch | 653 | 653 (100%) | 0 |

One of the four misses led to a common case that random edits rarely make: `<title>(.*?)</title>` against `<title>(.*)</title>` needs the ending twice. Every probe is now also tried doubled. After that, 758 of 760 in search mode and 655 of 655 in fullmatch, on the set the fix came from.

safety was scored on the 600 fresh patterns, labelled the same way (103 confirmed vulnerable, 402 labelled safe). It flagged 97 of 103 (94%), including all 5 exponential ones, 3 of which it called polynomial. It flagged one pattern labelled safe, `\[[^]]+\]\n?`. That one is quadratic in Python (0.020s at 8192 characters, 0.088s at 16,384); JavaScript reads `[^]]` differently, so the label doesn't apply. The scoring also showed that safety said "linear" when its 10-second budget ran out on a slow pattern. It now follows the slowest attack to a verdict.

The scripts are in `bench/`.

## Limits

- Recall is measured against what two other checks found. A difference all three miss isn't counted, so the real recall is lower than these numbers, by an unknown amount.
- The pairs are single edits of real patterns. An agent's rewrite can change more at once.
- The tuning and held-out numbers after fixes are on sets the fixes were made from; the fresh set is the honest one for compare, and it is 600 patterns.
- The safety table is on the set its fixes were made from, and that set is mostly edited copies: only 42 of the 293 vulnerable patterns are original corpus patterns, and all 5 exponential misses were copies of one pattern. The fresh safety result below is the honest one.
- 4 held-out pairs and 1 fresh pair were left out: they ran past the test's 2-minute limit per pair.
- recheck models JavaScript, not Python. Its safe labels are proofs for its own semantics; the vulnerable labels were kept only where Python's timing agreed. Of the 22 confirmed patterns safety still misses, 11 slow down while matching (`^(.*?)([^/\\]*?)(\.[^/\\.]*)?$` on a long line), which a failing attack can't reach, and 11 while failing.
- Timings depend on the machine. These ran on one 4-core cloud container. One full test run failed once; the failing test wasn't recorded. Of the 11 runs after it, all passed: 7 full ones and 4 of the safety tests alone, 7 of the 11 under extra CPU load.
