"""Running a pattern in a real regex engine, in a child process that can be killed.

A regex engine can spin inside one C call that no signal or thread can
interrupt, so every match runs in a separate ``sys.executable -c`` process. The
child imports nothing but the engine's module, which keeps it independent of the
caller's ``__main__`` and lets it behave the same from a script, a REPL, a
notebook or a test runner.

An engine is any importable module with ``re``'s API: ``compile`` returning an
object with ``fullmatch`` and ``search``. That covers Python's ``re`` and
Google's RE2 binding, which is the engine behind BigQuery and DuckDB.
"""

from __future__ import annotations

import importlib.util
import json
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass

__all__ = ["ENGINES", "Engine", "EngineUnavailable", "Match", "PatternError", "Outcome", "run"]

DEFAULT_TIMEOUT = 1.0
_STARTUP = 30.0  # seconds for the child to start and compile, not counted as match time


@dataclass(frozen=True)
class Engine:
    name: str
    module: str
    install: str
    description: str


ENGINES: dict[str, Engine] = {
    engine.name: engine
    for engine in (
        Engine("python", "re", "", "Python's built-in re"),
        Engine(
            "re2",
            "re2",
            "pip install 'regexbench[re2]'",
            "Google RE2, as used by BigQuery, DuckDB, Go and ClickHouse",
        ),
    )
}


class EngineUnavailable(RuntimeError):
    """The engine is unknown or its module is not installed."""


class PatternError(ValueError):
    """The engine refused to compile the pattern."""


@dataclass(frozen=True)
class Match:
    """What a pattern matched: where, which text, and each group's text."""

    start: int
    text: str
    groups: tuple[str | None, ...]


@dataclass(frozen=True)
class Outcome:
    """One text's result.

    matched is None when the text ran out of time, or when the engine raised on
    it (a text it cannot take, such as a lone surrogate in RE2); error says which.
    """

    matched: bool | None
    seconds: float
    error: str | None = None
    match: Match | None = None  # filled in when run() is asked for it

    @property
    def ran(self) -> bool:
        """False for a text left out after too many earlier ones hung."""
        return self.matched is not None or self.seconds > 0


# One flushed JSON line per text, so a child killed part way through still shows
# how far it got, which identifies the text that hung.
_CHILD = r"""
import sys
sys.path = [p for p in sys.path if p]  # not the caller's folder: it may hold a json.py
import importlib, json, time

request = json.loads(sys.stdin.read())
try:
    engine = importlib.import_module(request["module"])
    method = getattr(engine.compile(request["pattern"]), request["mode"])
except Exception as exc:
    detail = exc.args[0] if exc.args else ""
    if isinstance(detail, bytes):  # RE2's binding reports bytes
        detail = detail.decode("utf-8", "replace")
    print(json.dumps({"error": str(detail) or type(exc).__name__}), flush=True)
    raise SystemExit(0)
print(json.dumps("ready"), flush=True)

for text in request["texts"]:
    start = time.perf_counter()
    try:
        match = method(text)
    except Exception as exc:  # this text only; the pattern compiled
        error = "%s: %s" % (type(exc).__name__, exc)
        print(json.dumps([None, time.perf_counter() - start, error]), flush=True)
        continue
    seconds = time.perf_counter() - start
    found = None
    if match is not None and request["detail"]:
        found = [match.start(), match.group(), match.groups()]
    print(json.dumps([match is not None, seconds, None, found]), flush=True)
"""


def resolve(name: str) -> Engine:
    """Look up an engine by name, checking that its module is installed."""
    engine = ENGINES.get(name)
    if engine is None:
        known = ", ".join(sorted(ENGINES))
        raise EngineUnavailable(f"unknown engine {name!r}; known engines: {known}")
    if importlib.util.find_spec(engine.module) is None:
        raise EngineUnavailable(f"engine {name!r} is not installed: {engine.install}")
    return engine


def _batch(
    module: str, pattern: str, texts: list[str], mode: str, timeout: float, detail: bool
) -> tuple[list[Outcome], bool]:
    """Match texts in one child until one goes `timeout` seconds without an answer."""
    process = subprocess.Popen(
        [sys.executable, "-c", _CHILD],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    lines: queue.Queue[str | None] = queue.Queue()

    def drain() -> None:
        for line in process.stdout:  # type: ignore[union-attr]
            lines.put(line)
        lines.put(None)

    threading.Thread(target=drain, daemon=True).start()
    request = {
        "module": module,
        "pattern": pattern,
        "mode": mode,
        "texts": texts,
        "detail": detail,
    }
    try:
        process.stdin.write(json.dumps(request))  # type: ignore[union-attr]
        process.stdin.close()  # type: ignore[union-attr]
    except BrokenPipeError:  # pragma: no cover - child died before reading
        pass

    results: list[Outcome] = []
    ready = False
    error: str | None = None
    stuck = False
    # Read to end of output, not just one line per text, so a compile error
    # is seen even when there are no texts.
    while True:
        try:
            line = lines.get(timeout=timeout if ready else _STARTUP)
        except queue.Empty:
            stuck = True
            break
        if line is None:
            break
        message = json.loads(line)
        if message == "ready":
            ready = True
            continue
        if isinstance(message, dict):
            error = message["error"]
            break
        matched, seconds, failure, *found = message
        match = None
        if found and found[0] is not None:
            start, text, groups = found[0]
            match = Match(start, text, tuple(groups))
        results.append(Outcome(matched, seconds, failure, match))

    if process.poll() is None:
        process.kill()
    process.wait()
    if error is not None:
        raise PatternError(error)
    if stuck and not ready:
        raise PatternError(f"did not compile within {_STARTUP:g} seconds")
    if not stuck and len(results) < len(texts):
        raise RuntimeError(f"match worker exited after {len(results)} of {len(texts)} texts")
    return results, stuck


def run(
    pattern: str,
    texts: list[str],
    *,
    engine: str = "python",
    mode: str = "fullmatch",
    timeout: float = DEFAULT_TIMEOUT,
    max_timeouts: int | None = None,
    detail: bool = False,
) -> list[Outcome]:
    """Match `pattern` against every text and return one Outcome per text.

    `timeout` is per text. A text that runs out of time gets ``matched=None``
    and matching resumes after it in a fresh child. After `max_timeouts` of
    those, the remaining texts are left out: their outcome has ``ran`` False.
    `detail` fills in each outcome's ``match``.

    Raises PatternError if the engine will not compile the pattern, and
    EngineUnavailable if the engine is unknown or not installed.
    """
    if mode not in ("fullmatch", "search"):
        raise ValueError(f"mode must be 'fullmatch' or 'search', not {mode!r}")
    module = resolve(engine).module
    outcomes: list[Outcome] = []
    timeouts = 0
    # At least one child always runs, so a pattern that does not compile is
    # reported even when there are no texts.
    while True:
        results, stuck = _batch(module, pattern, texts[len(outcomes) :], mode, timeout, detail)
        outcomes.extend(results)
        if not stuck:
            return outcomes
        outcomes.append(Outcome(None, timeout))
        timeouts += 1
        if timeouts == max_timeouts:
            outcomes.extend(Outcome(None, 0.0) for _ in texts[len(outcomes) :])
        if len(outcomes) >= len(texts):
            return outcomes
