"""Find strings on which two patterns, or one pattern in two engines, disagree.

Every difference reported here is one a real engine produced, so it is real.
Finding none is not proof that there is none: it means none of the strings
tried turned one up.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .engines import DEFAULT_TIMEOUT, PatternError, run
from .probes import probes

__all__ = ["compare", "Comparison", "Difference"]


@dataclass(frozen=True)
class Difference:
    text: str
    matched_by: str  # "a" or "b"


@dataclass(frozen=True)
class Comparison:
    differences: list[Difference]  # the shortest ones, up to the limit asked for
    tried: int
    timeouts: list[str] = field(default_factory=list)  # timed out, or the engine raised on it
    found: int = 0  # every difference, including those past the limit
    skipped: int = 0  # non-ASCII strings left out by ascii=True
    mode: str = "fullmatch"

    @property
    def different(self) -> bool:
        return bool(self.differences)

    def summary(self, a: str = "a", b: str = "b") -> str:
        skipped = f", {self.skipped} non-ASCII skipped" if self.skipped else ""
        if not self.differences:
            line = f"no difference found ({self.mode}, {self.tried} strings tried{skipped})"
        else:
            count = self.found
            shown = (
                f", showing the shortest {len(self.differences)}"
                if count > len(self.differences)
                else ""
            )
            lines = [
                f"different on {count} string{'s' if count != 1 else ''} "
                f"({self.mode}, {self.tried} tried{skipped}{shown}):"
            ]
            for diff in self.differences:
                side = a if diff.matched_by == "a" else b
                lines.append(f"  {diff.text!r}  matched by {side} only")
            line = "\n".join(lines)
        if self.timeouts:
            line += f"\n{len(self.timeouts)} string(s) timed out or errored and were not compared"
        return line


def compare(
    a: str,
    b: str,
    *,
    engine: str = "python",
    engine_b: str | None = None,
    mode: str = "fullmatch",
    examples: Iterable[str] = (),
    ascii: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    limit: int = 5,
) -> Comparison:
    """Compare pattern `a` in `engine` with pattern `b` in `engine_b`.

    `engine_b` defaults to `engine`. Pass the same pattern twice with two
    engines to check portability. `examples` are tried along with the
    generated strings. `ascii` skips strings with non-ASCII characters.
    Up to `limit` differences come back, shortest first.

    >>> compare(r"[0-9]+", r"[0-9][0-9]*").different
    False
    >>> compare(r"a+", r"a*").differences[0]
    Difference(text='', matched_by='b')
    """
    texts = probes([a, b], examples)
    skipped = 0
    if ascii:
        kept = [text for text in texts if text.isascii()]
        skipped, texts = len(texts) - len(kept), kept
    sides = []
    for name, pattern, side_engine in (("a", a, engine), ("b", b, engine_b or engine)):
        try:
            sides.append(run(pattern, texts, engine=side_engine, mode=mode, timeout=timeout))
        except PatternError as exc:
            label = f"pattern {name} ({pattern!r})" if a != b else f"pattern {pattern!r}"
            raise PatternError(f"{label} in {side_engine}: {exc}") from exc
    left, right = sides

    differences: list[Difference] = []
    timeouts: list[str] = []
    for text, x, y in zip(texts, left, right, strict=True):
        if x.matched is None or y.matched is None:
            timeouts.append(text)
        elif x.matched != y.matched:
            differences.append(Difference(text, "a" if x.matched else "b"))
    return Comparison(differences[:limit], len(texts), timeouts, len(differences), skipped, mode)
