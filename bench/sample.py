"""Sample patterns from the LinguaFranca corpus that are not in the test data or a given list.

Usage: sample.py uniq-regexes-8.json OUT.txt COUNT SEED [EXCLUDE.txt ...]
Writes one JSON-encoded pattern per line, the form pairs.py reads.
"""

import json
import random
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
CHECKED_IN = Path(__file__).parent.parent / "tests" / "data" / "real_world_patterns.txt"


def read(path):
    return {json.loads(line) for line in open(path) if line.strip()}


if __name__ == "__main__":
    corpus, out, count, seed, *exclude = sys.argv[1:]
    seen = set().union(*(read(path) for path in [CHECKED_IN, *exclude]))
    pool = []
    for line in open(corpus):
        row = json.loads(line)
        pattern = row.get("pattern")
        if not isinstance(pattern, str) or pattern in seen or not 5 <= len(pattern) <= 300:
            continue
        if "pypi" not in row.get("useCount_registry_to_nModules", {}):
            continue
        if not re.search(r"[\\\[\]()*+?{}|^$.]", pattern):
            continue
        try:
            re.compile(pattern)
        except Exception:
            continue
        pool.append(pattern)
    with open(out, "w") as f:
        for pattern in random.Random(int(seed)).sample(pool, int(count)):
            f.write(json.dumps(pattern) + "\n")
