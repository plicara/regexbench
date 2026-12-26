"""Confirm recheck's 'vulnerable' labels by timing Python's re.search on its pumped attack.

A pattern is confirmed vulnerable when, on recheck's own attack shape, re.search takes at
least MIN_SECONDS at some length up to MAX_LEN and the time grows superlinearly.
Each timing runs in a child process with a hard timeout.

Usage: confirm_attacks.py labels.json out.json
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

MIN_SECONDS = 0.1
MAX_LEN = 16384  # the longest input regexbench's safety tries
CHILD = r"""
import re, sys, time, json
pattern, text = json.loads(sys.stdin.read())
c = re.compile(pattern)
t = time.perf_counter(); c.search(text); print(time.perf_counter() - t)
"""


def timed(pattern, text, limit=2.0):
    try:
        p = subprocess.run(
            [sys.executable, "-c", CHILD],
            input=json.dumps([pattern, text]),
            capture_output=True,
            text=True,
            timeout=limit,
        )
        return float(p.stdout) if p.returncode == 0 else None
    except subprocess.TimeoutExpired:
        return float("inf")


def attack(label, n):
    return "".join(p["prefix"] + p["pump"] * n for p in label["pumps"]) + (label["suffix"] or "")


def confirm(label):
    pump_len = sum(len(p["pump"]) for p in label["pumps"]) or 1
    series = []
    n = 2
    while True:
        text = attack(label, n)
        if len(text) > MAX_LEN:
            break
        seconds = timed(label["src"], text)
        if seconds is None:
            return {
                "src": label["src"],
                "confirmed": False,
                "why": "python error",
                "series": series,
            }
        series.append((len(text), seconds))
        if seconds == float("inf") or seconds >= 1.0:
            break
        n = n * 2 if label["complexity"] == "polynomial" else n + max(1, n // 4)
        if n * pump_len > MAX_LEN * 2:
            break
    slow = [s for _, s in series if s >= MIN_SECONDS]
    grows = len(series) >= 2 and (
        series[-1][1] == float("inf") or series[-1][1] >= 2.5 * max(series[-2][1], 1e-4)
    )
    return {
        "src": label["src"],
        "complexity": label["complexity"],
        "confirmed": bool(slow) and grows,
        "series": [(n, None if s == float("inf") else round(s, 5)) for n, s in series],
    }


if __name__ == "__main__":
    labels = [
        x for x in json.load(open(sys.argv[1])) if x["status"] == "vulnerable" and x.get("pumps")
    ]
    with ThreadPoolExecutor(2) as pool:
        out = list(pool.map(confirm, labels))
    json.dump(out, open(sys.argv[2], "w"))
    from collections import Counter

    print(Counter((o["complexity"], o["confirmed"]) for o in out))
