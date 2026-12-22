"""regexbench: check, compare and safety-test regular expressions in real engines.

    >>> from regexbench import check, compare, safety
    >>> check(r"^\\d{3}-\\d{4}$", match=["555-1234"], reject=["5551234"]).ok
    True
    >>> compare(r"\\d+", r"[0-9]+").differences[0].text
    '٣'
    >>> safety(r"^(a|aa)+$").risk
    'exponential'

Every answer comes from running a real engine, so every difference reported is
real. "No difference found" and "linear" mean nothing turned up in the strings
tried, not that nothing could.
"""

from importlib.metadata import PackageNotFoundError, version

from .check import Check, Failure, check
from .compare import Comparison, Difference, compare
from .engines import ENGINES, EngineUnavailable, Match, Outcome, PatternError, run
from .safety import Safety, safety

try:
    __version__ = version("regexbench")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0+unknown"

__all__ = [
    "ENGINES",
    "Check",
    "Comparison",
    "Difference",
    "EngineUnavailable",
    "Failure",
    "Match",
    "Outcome",
    "PatternError",
    "Safety",
    "check",
    "compare",
    "run",
    "safety",
]
