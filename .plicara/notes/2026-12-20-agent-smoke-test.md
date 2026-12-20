# Agent smoke test of 0.5.0 (2026-12-20)

## What was run

Ten small regex tasks of the kind an agent meets while coding: write a ZIP pattern, find what's wrong with a phone pattern, simplify a pattern, fix an ISBN pattern, judge `\d+` against `[0-9]+`, move a pattern to BigQuery, move a backreference to DuckDB, fix a ReDoS pattern, judge a safe pattern, and handle a pattern that doesn't compile.

Each task went to a fresh Haiku 5.5 agent with only the README and the installed `regexbench` command, three times (30 runs). Round 1 ran on the first build; rounds 2 and 3 ran after the round-1 fixes. Each agent reported its commands with exit codes, its answer and anything confusing. Answers with a final pattern were graded mechanically where the task allowed it (hidden examples for the ZIP task, compare against the intended pattern for tasks 3, 4 and 8, safety for task 8, an exhaustive check up to 6 characters for task 8 in round 1).

## Results

| Task | Right out of 3 | What went wrong |
| --- | ---: | --- |
| 1 ZIP code | 3 | nothing |
| 2 broken phone pattern | 3 | one run wrote an untested fix, then withdrew it |
| 3 simplify | 3 | nothing |
| 4 ISBN | 3 | one run hit a shell quoting slip and read it as a tool error |
| 5 `\d+` vs `[0-9]+` | 3 | nothing |
| 6 Python to BigQuery | 3 | compare missed a real trailing-newline difference in one run (the agent found it with its own examples) |
| 7 backreference in DuckDB | 3 | one run forgot `--search` at first |
| 8 fix ReDoS | 3 | nothing |
| 9 is it safe | 3 | nothing |
| 10 pattern doesn't compile | 3 | nothing |

Every run reached a right answer. No run claimed a "no difference" or "linear" result was a proof.

## What changed because of it

After round 1:
- compare shows the full count, the number tried, how many non-ASCII strings `--ascii` left out, and that only the shortest are shown.
- compare's JSON names both sides.
- safety names its mode.
- Errors name the pattern and the engine.
- A closed pipe prints no traceback.
- The README documents `-m`/`-r`, every JSON shape, `--ascii`, `(?a)`, common Python/RE2 differences, exit code 2 and shell quoting.

After rounds 2 and 3:
- Probe generation shares its 2000-string budget between seeds in turn. Before, it dropped the longest strings first, which always included `seed + "\n"`. That caused the task 6 miss. On the 1,038 validation pairs it now finds 578 of 586 known differences, up from 577, with no false ones.
- check and compare name their mode.
- The README says when compare needs `--search`.
- An error on a pattern compared with itself no longer says "pattern b".
- A bad `--examples` file says what shape it should have.
- The README explains:
  - Anchors are optional in fullmatch.
  - `(?a)` goes before `^`.
  - `٣` stands for every non-ASCII digit, fullwidth included.
  - What `--examples` means for compare.

Two reruns on the final build (tasks 6 and 9) were right. In task 6, compare found the trailing-newline difference unaided, and in task 9 the agent placed `(?a)` correctly.

## Left as is

- Two runs asked for fullwidth digits in the generated strings. The generator tries one character per class on purpose; the README now says so.
- One run reported check giving 9/10 and then 8/10 on the same command. Twenty reruns on its file all gave 8/10, so it was most likely an earlier command with different input.
- One run wanted a warning when the same string is given to both `-m` and `-r`.

## Limits

These are ten tasks written by the same agent that built the tool, run on one small model, three times each. They show the README and output are usable by an agent and caught one real gap; they are not a measure of how often the tool catches bugs in general.
