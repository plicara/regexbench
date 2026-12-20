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
from .probes import pumps

__all__ = ["safety", "Safety"]

_LENGTHS = [16 * 2**step for step in range(11)]  # 16 to 16,384 characters
_SUFFIXES = ("!", "\x00", "\n")
_NOISE = 0.005  # timings below this are too small to read growth from
_GROWING = 3.0  # time ratio per doubling: about 2 is linear, 4 quadratic, 8 cubic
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


def _growth(series: list[tuple[int, float]]) -> list[float]:
    readable = [seconds for _, seconds in series if seconds >= _NOISE]
    return [later / earlier for earlier, later in zip(readable, readable[1:], strict=False)]


def _worst(series: dict[int, list[tuple[int, float]]]) -> tuple[float, int | None]:
    """The fastest-growing attack whose last two doublings both grew, if any."""
    worst: tuple[float, int | None] = (0.0, None)
    for index, history in series.items():
        ratios = _growth(history)
        if len(ratios) >= 2 and min(ratios[-2:]) >= _GROWING and max(ratios) > worst[0]:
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
    `timeout` is the most one attack string may take; `budget` caps the total
    wall-clock time spent.

    >>> safety(r"^(a|aa)+$").risk
    'exponential'
    >>> safety(r"^\\d{3}-\\d{4}$").risk
    'linear'
    """
    try:
        run(pattern, [], engine=engine, mode=mode)  # report a bad pattern before timing anything
    except PatternError as exc:
        raise PatternError(f"pattern {pattern!r} in {engine}: {exc}") from exc
    candidates = [(p, b, s) for p, b in pumps(pattern)[:8] for s in _SUFFIXES]
    series: dict[int, list[tuple[int, float]]] = {i: [] for i in range(len(candidates))}
    started = time.monotonic()

    for length in _LENGTHS if candidates else []:
        texts = [_attack(*candidate, length) for candidate in candidates]
        outcomes = run(
            pattern, texts, engine=engine, mode=mode, timeout=timeout, stop_at_timeout=True
        )
        for index, outcome in enumerate(outcomes):
            if outcome.error is not None:  # the engine raised on this text: no timing
                continue
            if outcome.matched is None and outcome.seconds:  # this one hung
                history = series[index] + [(length, None)]
                risk = "exponential" if length <= 256 else "polynomial"
                return Safety(risk, texts[index], history, mode)  # type: ignore[arg-type]
            series[index].append((length, outcome.seconds))
        worst = _worst(series)
        if worst[1] is not None or time.monotonic() - started > budget:
            break

    worst = _worst(series)
    if worst[1] is None:
        return Safety("linear", mode=mode)
    index = worst[1]
    risk = "exponential" if worst[0] >= _EXPLODING else "polynomial"
    attack = _attack(*candidates[index], series[index][-1][0])
    return Safety(risk, attack, series[index], mode)  # type: ignore[arg-type]
