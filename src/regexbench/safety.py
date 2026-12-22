"""Time a pattern on growing attack strings to see whether it can hang.

Backtracking engines can take time that grows polynomially or exponentially
with the input. The attack strings are built from the pattern's own repeats:
the text that reaches a repeat, one pass through its body repeated many times,
and a character that makes the match fail at the end.

This is a screen, not a proof. It reports "linear" when none of its attack
strings slowed the engine down, which is not the same as "no string can".
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .engines import PatternError, run
from .probes import UNREADABLE, parses, pumps

__all__ = ["safety", "Safety"]

_LENGTHS = [16 * 2**step for step in range(11)]  # 16 to 16,384 characters
# Past the last length, only attacks still growing go on, so a quadratic that is
# just above the noise at 16,384 characters still shows.
_LONGER = [32_768, 65_536, 131_072]
_SUFFIXES = ("!", "\x00", "\n")
_FAILING = 3  # endings kept per attack: ones that make a short attack fail
_NOISE = 0.005  # timings below this are too small to read growth from
_GROWING = 3.0  # time ratio per doubling: about 2 is linear, 4 quadratic, 8 cubic
_STILL_GROWING = 2.5  # a last doubling at least this keeps an attack going past 16,384
_EXPLODING = 50.0


@dataclass(frozen=True)
class Safety:
    risk: str  # "linear", "polynomial" or "exponential"
    attack: str | None = None
    timings: list[tuple[int, float | None]] = field(default_factory=list)
    mode: str = "search"

    @property
    def ok(self) -> bool:
        return self.risk == "linear"

    def summary(self) -> str:
        if self.attack is None:
            return f"{self.risk} ({self.mode}): no attack string slowed it down"
        shown = ", ".join(
            f"{'timed out' if seconds is None else f'{seconds:.3g}s'} at {length} chars"
            for length, seconds in self.timings[-3:]
        )
        attack = (
            repr(self.attack)
            if len(self.attack) <= 60
            else (f"{self.attack[:30]!r} ... {self.attack[-10:]!r} ({len(self.attack)} chars)")
        )
        return f"{self.risk} ({self.mode}): {shown}\nattack: {attack}"


def _attack(prefix: str, pump: str, suffix: str, length: int) -> str:
    return prefix + pump * max(1, length // len(pump)) + suffix


def _candidates(pattern: str, engine: str, mode: str, timeout: float) -> list[tuple]:
    """Attacks to time: (prefix, pump, suffix).

    Each repeat gives one: the text that reaches it, then its body many times.
    In search mode the lead-in and body repeated together is another, since a
    search retries from every position. An attack only backtracks if its ending
    makes the match fail, so endings are the usual three plus the pattern's own
    characters, keeping the first few that make a short attack fail.
    """
    pumped = pumps(pattern)[:8]
    if mode == "search":
        pumped += [("", prefix + body) for prefix, body in pumped if prefix]
    endings = list(dict.fromkeys([*_SUFFIXES, *pattern]))
    trial = [(p, b, s) for p, b in pumped for s in endings]
    if not trial:
        return []
    outcomes = run(
        pattern,
        [_attack(*candidate, _LENGTHS[0]) for candidate in trial],
        engine=engine,
        mode=mode,
        timeout=timeout,
        max_timeouts=1,  # a hang here is kept, and so is every text after it
    )
    kept: list[tuple] = []
    for prefix, body in pumped:
        failing = [
            candidate
            for candidate, outcome in zip(trial, outcomes, strict=True)
            if candidate[:2] == (prefix, body) and outcome.matched is not True
        ]
        kept += failing[:_FAILING] or [(prefix, body, _SUFFIXES[0])]
    return list(dict.fromkeys(kept))


def _growth(series: list[tuple[int, float]]) -> list[float]:
    readable = [seconds for _, seconds in series if seconds >= _NOISE]
    return [later / earlier for earlier, later in zip(readable, readable[1:], strict=False)]


def _worst(series: dict[int, list[tuple[int, float]]]) -> tuple[float, int | None]:
    """The fastest-growing attack whose last two doublings grew, if any."""
    worst: tuple[float, int | None] = (0.0, None)
    for index, history in series.items():
        ratios = _growth(history)
        # The last two doublings together, so one noisy reading doesn't hide growth.
        if len(ratios) >= 2 and ratios[-1] * ratios[-2] >= _GROWING**2 and max(ratios) > worst[0]:
            worst = (max(ratios), index)
    return worst


def safety(
    pattern: str,
    *,
    engine: str = "python",
    mode: str = "search",
    timeout: float = 1.0,
    budget: float = 10.0,
) -> Safety:
    """Report how matching time grows as attack strings get longer.

    `mode` defaults to "search", the worst case for a backtracking engine.
    `timeout` is the most one attack string may take; after `budget`
    seconds only the slowest attack is followed further.

    >>> safety(r"^(a|aa)+$").risk
    'exponential'
    >>> safety(r"^\\d{3}-\\d{4}$").risk
    'linear'
    """
    try:
        run(pattern, [], engine=engine, mode=mode)  # report a bad pattern before timing anything
    except PatternError as exc:
        raise PatternError(f"pattern {pattern!r} in {engine}: {exc}") from exc
    if not parses(pattern):
        raise ValueError(f"cannot test pattern {pattern!r}: {UNREADABLE}")
    candidates = _candidates(pattern, engine, mode, timeout)
    series: dict[int, list[tuple[int, float]]] = {i: [] for i in range(len(candidates))}
    started = time.monotonic()

    active = list(range(len(candidates)))
    for length in _LENGTHS + _LONGER if candidates else []:
        if length > _LENGTHS[-1]:
            active = [i for i in active if _growth(series[i])[-1:] >= [_STILL_GROWING]]
            if not active:
                break
        texts = [_attack(*candidates[i], length) for i in active]
        outcomes = run(pattern, texts, engine=engine, mode=mode, timeout=timeout, max_timeouts=1)
        for index, outcome in zip(active, outcomes, strict=False):
            if outcome.error is not None:  # the engine raised on this text: no timing
                continue
            if outcome.matched is None and outcome.ran:  # this one hung
                history = series[index] + [(length, None)]
                risk = "exponential" if length <= 256 else "polynomial"
                attack = _attack(*candidates[index], length)
                return Safety(risk, attack, history, mode)  # type: ignore[arg-type]
            series[index].append((length, outcome.seconds))
        if _worst(series)[1] is not None:
            break
        if time.monotonic() - started > budget:
            # Stopping here would call a slow pattern linear, so follow the slowest attack.
            active = [max(active, key=lambda i: series[i][-1][1] if series[i] else 0.0)]

    worst = _worst(series)
    if worst[1] is None:
        return Safety("linear", mode=mode)
    index = worst[1]
    risk = "exponential" if worst[0] >= _EXPLODING else "polynomial"
    attack = _attack(*candidates[index], series[index][-1][0])
    return Safety(risk, attack, series[index], mode)  # type: ignore[arg-type]
