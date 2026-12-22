"""Run regexbench's safety() on labelled patterns and score it.

Labels: V = recheck found an attack and Python's re confirmed the slowdown (confirm_attacks.py);
        S = recheck's automaton checker proved it safe.
Usage: score_safety.py labels.json confirmed.json out.json [workers]
"""

import json
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

warnings.filterwarnings("ignore")


def one(item):
    src, label = item
    from regexbench import safety

    start = time.perf_counter()
    try:
        r = safety(src)
        return {
            "src": src,
            "label": label,
            "risk": r.risk,
            "attack": r.attack,
            "timings": r.timings,
            "seconds": round(time.perf_counter() - start, 2),
        }
    except Exception as exc:
        return {"src": src, "label": label, "risk": "error", "error": str(exc)[:120]}


if __name__ == "__main__":
    labels = json.load(open(sys.argv[1]))
    confirmed = {c["src"]: c for c in json.load(open(sys.argv[2]))}
    items = [(c["src"], "V-" + c["complexity"]) for c in confirmed.values() if c["confirmed"]]
    items += [
        (x["src"], "S") for x in labels if x["status"] == "safe" and x["checker"] == "automaton"
    ]
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    with ProcessPoolExecutor(workers) as pool:
        out = list(pool.map(one, items, chunksize=1))
    json.dump(out, open(sys.argv[3], "w"))
    from collections import Counter

    for (label, risk), n in sorted(Counter((o["label"], o["risk"]) for o in out).items()):
        print(f"{label:16} {risk:12} {n}")
