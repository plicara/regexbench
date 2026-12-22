"""Check a pattern against strings it should match and strings it should reject."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .engines import DEFAULT_TIMEOUT, PatternError, run

__all__ = ["check", "Check", "Failure"]


@dataclass(frozen=True)
class Failure:
    text: str
    expected: bool  # True: should have matched
    got: bool | None  # None: timed out, or the engine raised on it
    error: str | None = None  # what the engine raised, if it did

    def describe(self) -> str:
        if self.error is not None:
            return f"{self.text!r} could not be matched: {self.error}"
        if self.got is None:
            return f"{self.text!r} timed out"
        if self.expected:
            return f"{self.text!r} was rejected but should have matched"
        return f"{self.text!r} was matched but should have been rejected"


@dataclass(frozen=True)
class Check:
    total: int
    failures: list[Failure]
    mode: str = "fullmatch"

    @property
    def ok(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        passed = self.total - len(self.failures)
        return "\n".join(
            [f"{passed}/{self.total} correct ({self.mode})"] + [f.describe() for f in self.failures]
        )


def check(
    pattern: str,
    match: Iterable[str] = (),
    reject: Iterable[str] = (),
    *,
    engine: str = "python",
    mode: str = "fullmatch",
    timeout: float = DEFAULT_TIMEOUT,
) -> Check:
    """Run `pattern` on every string and report the ones that came out wrong.

    A string that times out counts as a failure. Raises ValueError when there
    are no strings, since passing none of them says nothing about the pattern.

    >>> check(r"\\d{3}-\\d{4}", match=["555-1234"], reject=["5551234"]).ok
    True
    """
    expected = [(text, True) for text in match] + [(text, False) for text in reject]
    texts = [text for text, _ in expected]
    try:
        outcomes = run(pattern, texts, engine=engine, mode=mode, timeout=timeout)
    except PatternError as exc:
        raise PatternError(f"pattern {pattern!r} in {engine}: {exc}") from exc
    if not expected:
        raise ValueError("nothing to check: give at least one string to match or reject")
    failures = [
        Failure(text, want, outcome.matched, outcome.error)
        for (text, want), outcome in zip(expected, outcomes, strict=True)
        if outcome.matched is not want
    ]
    return Check(len(expected), failures, mode)
