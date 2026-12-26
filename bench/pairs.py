"""Make pattern pairs: each real-world pattern against small edits of itself.

Usage: pairs.py PATTERNS.txt OUT.json [per_pattern]
"""

import json
import random
import re
import sys
import warnings

warnings.filterwarnings("ignore")

TOKEN_EDITS = [
    ("+", "*"),
    ("*", "+"),
    ("?", ""),
    ("+", ""),
    ("*", ""),
    ("*?", "*"),
    ("+", "+?"),
    (r"\d", "[0-9]"),
    (r"\w", "[a-zA-Z0-9_]"),
    (r"\s", " "),
    (r"\s", "[ \t]"),
    (".", "[^\n]"),
    ("$", ""),
    ("^", ""),
    ("$", r"\Z"),
    ("a-z", "a-y"),
    ("A-Z", "B-Z"),
    ("0-9", "1-9"),
    ("{2,", "{3,"),
    ("{1,", "{0,"),
    (",}", ",9}"),
    ("|", ""),
    ("[^", "["),
    ("(?:", "("),
    (".", r"\."),
    (r"\.", "."),
    ("-", ""),
    (r"\b", ""),
]


def compiles(pattern):
    try:
        re.compile(pattern)
        return True
    except Exception:
        return False


def edits(pattern, rng):
    out = []
    for old, new in TOKEN_EDITS:
        starts = [m.start() for m in re.finditer(re.escape(old), pattern)]
        if starts:
            at = rng.choice(starts)
            out.append(pattern[:at] + new + pattern[at + len(old) :])
    # delete or duplicate one character, add (?i), drop one class member
    if len(pattern) > 2:
        at = rng.randrange(len(pattern))
        out.append(pattern[:at] + pattern[at + 1 :])
        out.append(pattern[:at] + pattern[at] + pattern[at:])
    out.append("(?i)" + pattern)
    for m in re.finditer(r"\[([^\]\\]{3,})\]", pattern):
        body = m.group(1)
        k = rng.randrange(len(body))
        out.append(pattern[: m.start(1)] + body[:k] + body[k + 1 :] + pattern[m.end(1) :])
        break
    return [q for q in dict.fromkeys(out) if q != pattern and compiles(q)]


if __name__ == "__main__":
    rng = random.Random(int(sys.argv[4]) if len(sys.argv) > 4 else 20261220)
    per = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    patterns = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
    pairs = []
    for p in patterns:
        if not compiles(p) or len(p) > 300:
            continue
        options = edits(p, rng)
        rng.shuffle(options)
        pairs += [[p, q] for q in options[:per]]
    json.dump(pairs, open(sys.argv[2], "w"), ensure_ascii=False)
    print(len(pairs), "pairs from", len(patterns), "patterns")
