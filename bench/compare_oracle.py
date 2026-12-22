"""Measure how often compare() misses a real difference, against two independent searches.

For each pattern pair, a difference is looked for three ways:
  compare   - regexbench's own probes
  hyp       - Hypothesis: strings drawn from from_regex(a), from_regex(b) and text(),
              searching for one the two patterns disagree on (shares no code with regexbench)
  brute     - every string up to length L over a small alphabet built from the patterns
Every reported difference is re-checked with the engine directly. A pair "differs" if any
search found a confirmed difference. compare's recall = pairs it caught / pairs that differ.

A difference is a string only one pattern matches, or one both match with different text,
position or groups (groups only when both patterns have the same number). With --match-only,
only the first kind counts.

Usage: compare_oracle.py PAIRS.json OUT.json [--mode fullmatch|search] [--engine-b re2]
                         [--match-only]
Results are appended to OUT.jsonl as they finish, so a stopped run resumes; delete it to start over.
PAIRS.json: list of [a, b] (b may equal a when --engine-b is set).
"""

from __future__ import annotations

import itertools
import json
import multiprocessing as mp
import re
import signal
import sys
import warnings

warnings.filterwarnings("ignore")

PAIR_SECONDS = 40
BRUTE_LIMIT = 30_000


def matcher(pattern, engine, mode):
    if engine == "re2":
        import re2

        compiled = re2.compile(pattern)
    else:
        compiled = re.compile(pattern)
    return compiled.groups, compiled.fullmatch if mode == "fullmatch" else compiled.search


def views(a, b, mode, engine_b, match_only):
    """What each pattern did to a text, in a form that can be compared with !=."""
    (na, ma), (nb, mb) = matcher(a, "python", mode), matcher(b, engine_b or "python", mode)

    def view(method):
        def look(text):
            match = method(text)
            if match is None or match_only:
                return match is not None
            return match.start(), match.group(), match.groups() if na == nb else None

        return look

    return view(ma), view(mb)


def alphabet(a, b):
    literals = [
        ch for ch in dict.fromkeys(a + b) if ch.isprintable() and ch not in "\\()[]{}^$*+?|"
    ]
    base = list("aZ0_ \n!") + ["\u00e9", "\u0663"]
    chars = list(dict.fromkeys(literals[:10] + base))
    return chars


def brute(fa, fb, chars):
    count = 0
    for length in range(0, 8):
        if count + len(chars) ** length > BRUTE_LIMIT:
            return None, length - 1
        for combo in itertools.product(chars, repeat=length):
            text = "".join(combo)
            count += 1
            if fa(text) != fb(text):
                return text, length
    return None, 7


def hyp(a, b, fa, fb, mode):
    from hypothesis import HealthCheck, Phase, find, settings
    from hypothesis import strategies as st
    from hypothesis.errors import NoSuchExample

    full = mode == "fullmatch"
    parts = [st.text(max_size=20)]
    for pattern in dict.fromkeys([a, b]):
        try:
            parts.append(st.from_regex(re.compile(pattern), fullmatch=full))
        except Exception:
            pass
    strategy = st.one_of(parts)
    try:
        return find(
            strategy,
            lambda s: fa(s) != fb(s),
            settings=settings(
                max_examples=1500,
                deadline=None,
                database=None,
                phases=[Phase.explicit, Phase.generate],
                suppress_health_check=list(HealthCheck),
            ),
        )
    except NoSuchExample:
        return None


def alarm(*_):
    raise TimeoutError


def one(job):
    a, b, mode, engine_b, match_only = job
    from regexbench.compare import compare

    signal.signal(signal.SIGALRM, alarm)
    row = {"a": a, "b": b}
    try:
        fa, fb = views(a, b, mode, engine_b, match_only)
    except Exception as exc:
        row["skip"] = f"compile: {exc}"
        return row
    try:
        signal.alarm(PAIR_SECONDS)
        r = compare(a, b, engine_b=engine_b, mode=mode, match_only=match_only, limit=10**6)
        row["compare"] = [d.text for d in r.differences[:3]]
        row["compare_false"] = [d.text for d in r.differences if fa(d.text) == fb(d.text)]
        row["tried"] = r.tried
    except TimeoutError:
        row["compare"] = None
        row["compare_timeout"] = True
    except Exception as exc:
        row["skip"] = f"compare: {exc}"
        return row
    finally:
        signal.alarm(0)
    for name, search in (
        ("hyp", lambda: hyp(a, b, fa, fb, mode)),
        ("brute", lambda: brute(fa, fb, alphabet(a, b))[0]),
    ):
        try:
            signal.alarm(PAIR_SECONDS)
            found = search()
            row[name] = found if found is None or fa(found) != fb(found) else None
        except TimeoutError:
            row[name] = None
            row[name + "_timeout"] = True
        except Exception as exc:
            row[name] = None
            row[name + "_error"] = str(exc)[:100]
        finally:
            signal.alarm(0)
    return row


def summarize(rows):
    rows = [r for r in rows if "skip" not in r]
    differ = [
        r
        for r in rows
        if r.get("compare") or r.get("hyp") is not None or r.get("brute") is not None
    ]
    caught = [r for r in differ if r.get("compare")]
    missed = [r for r in differ if not r.get("compare")]
    false = sum(len(r.get("compare_false", [])) for r in rows)
    print(f"pairs run: {len(rows)}   pairs that differ: {len(differ)}")
    print(f"compare caught {len(caught)}/{len(differ)} = {len(caught) / max(1, len(differ)):.1%}")
    print(
        f"hyp caught {sum(r.get('hyp') is not None for r in differ)}, "
        f"brute caught {sum(r.get('brute') is not None for r in differ)}"
    )
    alone = [r for r in caught if r.get("hyp") is None and r.get("brute") is None]
    print(f"found only by compare: {len(alone)}")
    print(f"false differences from compare: {false}")
    print(
        f"timeouts: compare {sum(bool(r.get('compare_timeout')) for r in rows)}, "
        f"hyp {sum(bool(r.get('hyp_timeout')) for r in rows)}"
    )
    return missed


def _child(job, queue):
    queue.put(one(job))


def run_all(todo, workers=4, hard=120):
    """One process per pair, killed after `hard` seconds (an alarm can be swallowed)."""
    import time

    running = []
    todo = list(todo)
    while todo or running:
        while todo and len(running) < workers:
            job = todo.pop(0)
            queue = mp.Queue()
            proc = mp.Process(target=_child, args=(job, queue))
            proc.start()
            running.append((proc, queue, job, time.monotonic()))
        time.sleep(0.05)
        for entry in list(running):
            proc, queue, job, start = entry
            if not queue.empty():
                result = queue.get()
                proc.join()
                running.remove(entry)
                yield result
            elif time.monotonic() - start > hard:
                proc.kill()
                proc.join()
                running.remove(entry)
                yield {"a": job[0], "b": job[1], "skip": "hard timeout"}
            elif not proc.is_alive():
                running.remove(entry)
                try:
                    yield queue.get(timeout=2)
                except Exception:
                    yield {"a": job[0], "b": job[1], "skip": "worker died"}


if __name__ == "__main__":
    pairs = json.load(open(sys.argv[1]))
    mode = sys.argv[sys.argv.index("--mode") + 1] if "--mode" in sys.argv else "fullmatch"
    engine_b = sys.argv[sys.argv.index("--engine-b") + 1] if "--engine-b" in sys.argv else None
    jobs = [(a, b, mode, engine_b, "--match-only" in sys.argv) for a, b in pairs]
    stream = sys.argv[2] + "l"
    done = {}
    try:
        for line in open(stream):
            r = json.loads(line)
            done[(r["a"], r["b"])] = r
    except FileNotFoundError:
        pass
    todo = [j for j in jobs if (j[0], j[1]) not in done]
    print(f"resuming: {len(done)} done, {len(todo)} to run", file=sys.stderr)
    with open(stream, "a") as out:
        for r in run_all(todo):
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
            out.flush()
            done[(r["a"], r["b"])] = r
    rows = [done[(j[0], j[1])] for j in jobs if (j[0], j[1]) in done]
    json.dump(rows, open(sys.argv[2], "w"), ensure_ascii=False, indent=0)
    missed = summarize(rows)
    for r in missed[:40]:
        print(
            "MISS",
            repr(r["a"]),
            repr(r["b"]),
            "hyp:",
            repr(r.get("hyp")),
            "brute:",
            repr(r.get("brute")),
        )
