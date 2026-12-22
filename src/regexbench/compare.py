"""Find strings on which two patterns, or one pattern in two engines, disagree.

They disagree when only one matches, or when both match but not the same text,
not at the same place, or with different groups. Every difference reported is
one a real engine produced, so it is real. Finding none is not proof that there
is none: it means none of the strings tried turned one up.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .engines import DEFAULT_TIMEOUT, Match, Outcome, PatternError, run
from .probes import UNREADABLE, parses, probes

__all__ = ["compare", "Comparison", "Difference"]

_MAX_TIMEOUTS = 5  # per pattern; a pattern that hangs on five strings hangs on many


@dataclass(frozen=True)
class Difference:
    text: str
    matched_by: str  # "a", "b", or "both" when they matched differently
    a: Match | None = None  # what each side matched, when both did
    b: Match | None = None

    def describe(self, a: str, b: str) -> str:
        if self.a is None or self.b is None:
            return f"matched by {a if self.matched_by == 'a' else b} only"
        if self.a.text != self.b.text:
            return f"{a} matches {self.a.text!r}, {b} matches {self.b.text!r}"
        if self.a.start != self.b.start:
            return f"{a} matches at {self.a.start}, {b} at {self.b.start}"
        pairs = zip(self.a.groups, self.b.groups, strict=True)
        number, (x, y) = next((n, p) for n, p in enumerate(pairs, 1) if p[0] != p[1])
        return f"group {number} is {x!r} in {a}, {y!r} in {b}"


@dataclass(frozen=True)
class Comparison:
    differences: list[Difference]  # up to the limit asked for
    tried: int  # strings both patterns were run on
    timeouts: list[str] = field(default_factory=list)  # timed out, or the engine raised on it
    found: int = 0  # every difference, including those past the limit
    skipped: int = 0  # non-ASCII strings left out by ascii=True
    mode: str = "fullmatch"
    untried: int = 0  # strings left out after too many timed out
    groups: tuple[int, int] | None = None  # group counts, when they differ

    @property
    def different(self) -> bool:
        return bool(self.differences)

    @property
    def inconclusive(self) -> bool:
        """No difference found, but too little was compared to say so."""
        return not self.different and (self.untried > 0 or self.tried == len(self.timeouts))

    def summary(self, a: str = "a", b: str = "b") -> str:
        skipped = f", {self.skipped} non-ASCII skipped" if self.skipped else ""
        if not self.differences:
            verdict = "inconclusive" if self.inconclusive else "no difference found"
            lines = [f"{verdict} ({self.mode}, {self.tried} strings tried{skipped})"]
        else:
            count = self.found
            shown = f", showing {len(self.differences)}" if count > len(self.differences) else ""
            lines = [
                f"different on {count} string{'s' if count != 1 else ''} "
                f"({self.mode}, {self.tried} tried{skipped}{shown}):"
            ]
            lines += [f"  {diff.text!r}  {diff.describe(a, b)}" for diff in self.differences]
        if self.groups:
            lines.append(
                f"groups were not compared: {a} has {self.groups[0]}, {b} has {self.groups[1]}"
            )
        if self.timeouts:
            lines.append(
                f"{len(self.timeouts)} string(s) timed out or errored and were not compared"
            )
        if self.untried:
            lines.append(
                f"stopped there, with {self.untried} strings untried: "
                "a pattern may hang, so run safety on both"
            )
        return "\n".join(lines)


def _difference(text: str, x: Outcome, y: Outcome) -> Difference | None:
    if x.matched != y.matched:
        return Difference(text, "a" if x.matched else "b")
    if x.match is None or y.match is None:
        return None
    same = (x.match.start, x.match.text) == (y.match.start, y.match.text)
    # With different group counts there is no telling which group stands for which.
    if same and len(x.match.groups) == len(y.match.groups):
        same = x.match.groups == y.match.groups
    return None if same else Difference(text, "both", x.match, y.match)


def compare(
    a: str,
    b: str,
    *,
    engine: str = "python",
    engine_b: str | None = None,
    mode: str = "fullmatch",
    examples: Iterable[str] = (),
    ascii: bool = False,
    match_only: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    limit: int = 5,
) -> Comparison:
    """Compare pattern `a` in `engine` with pattern `b` in `engine_b`.

    `engine_b` defaults to `engine`. Pass the same pattern twice with two
    engines to check portability. `examples` are tried along with the
    generated strings. `ascii` skips strings with non-ASCII characters.
    `match_only` looks only at whether each pattern matches, not at what.
    Up to `limit` differences come back: first the strings only one pattern
    matches, then those both match differently, each shortest first.

    >>> compare(r"[0-9]+", r"[0-9][0-9]*").different
    False
    >>> compare(r"a+", r"a*").differences[0].matched_by
    'b'
    >>> compare(r"a.*b", r"a.*?b", mode="search").differences[0].b.text
    'ab'
    """
    examples = list(examples)
    # Examples first, so a pattern that hangs on generated strings still meets them.
    texts = list(dict.fromkeys([*examples, *probes([a, b], examples)]))
    skipped = 0
    if ascii:
        kept = [text for text in texts if text.isascii()]
        skipped, texts = len(texts) - len(kept), kept
    total = len(texts)
    sides = []
    for name, pattern, side_engine in (("a", a, engine), ("b", b, engine_b or engine)):
        try:
            outcomes = run(
                pattern,
                texts,
                engine=side_engine,
                mode=mode,
                timeout=timeout,
                max_timeouts=_MAX_TIMEOUTS,
                detail=not match_only,
            )
        except PatternError as exc:
            label = f"pattern {name} ({pattern!r})" if a != b else f"pattern {pattern!r}"
            raise PatternError(f"{label} in {side_engine}: {exc}") from exc
        sides.append(outcomes)
        texts = texts[: sum(outcome.ran for outcome in outcomes)]
    if not examples and not (parses(a) or parses(b)):
        raise ValueError(f"cannot compare pattern {a!r}: {UNREADABLE}; pass examples to try")

    differences: list[Difference] = []
    timeouts: list[str] = []
    groups = None
    for text, x, y in zip(texts, *sides, strict=False):  # b may have stopped before a
        if x.matched is None or y.matched is None:
            timeouts.append(text)
            continue
        if x.match and y.match and len(x.match.groups) != len(y.match.groups):
            groups = (len(x.match.groups), len(y.match.groups))
        difference = _difference(text, x, y)
        if difference:
            differences.append(difference)
    differences.sort(key=lambda d: (d.matched_by == "both", len(d.text), d.text))
    return Comparison(
        differences[:limit],
        len(texts),
        timeouts,
        len(differences),
        skipped,
        mode,
        total - len(texts),
        groups,
    )
