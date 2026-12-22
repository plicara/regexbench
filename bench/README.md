# Benchmark scripts

These measured compare and safety against checks that don't share their code. They are not part of the package or of `make check`. Results and limits are in `.plicara/notes/`.

You need the LinguaFranca corpus (github.com/VTLeeLab/LinguaFranca-FSE19, its `data/production-regexes/uniq-regexes-8.json`), Hypothesis for compare, and Node with the `recheck` package for safety. A 600-pattern run takes about 10 minutes on four cores. Use a new seed after changing the code: a set you have fixed misses from no longer gives an honest number.

compare:

```bash
uv run python bench/sample.py uniq-regexes-8.json patterns.txt 600 SEED
uv run python bench/pairs.py patterns.txt pairs.json 3 SEED
uv run --with hypothesis python bench/compare_oracle.py pairs.json out.json --mode search
```

safety, with `patterns.json` holding the same patterns as one JSON array:

```bash
node bench/label.mjs patterns.json > labels.json
uv run python bench/confirm_attacks.py labels.json confirmed.json
uv run python bench/score_safety.py labels.json confirmed.json out.json
```

Run the safety scripts on an otherwise idle machine, since they time things.
