"""Strings worth trying a pattern on.

The parse tree comes from Python's own regex parser, so there is no grammar here
to keep in step with ``re``. Nothing in this module decides whether a string
matches; engines do that. A gap here can only mean a difference goes unseen,
never that one is reported wrongly.

Two kinds of string come out: members, which the walker expects the pattern to
match, and near misses, which are members with one small change (a character
dropped, doubled or swapped, a trailing newline, the case flipped). Members
built through lookaround or backreferences are best guesses, which is fine for
a probe.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable

try:  # Python 3.11 renamed sre_parse; the tree is the same.
    from re import _constants as _c  # type: ignore[attr-defined]
    from re import _parser as _p  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - Python 3.10
    import sre_constants as _c  # type: ignore[no-redef]
    import sre_parse as _p  # type: ignore[no-redef]

__all__ = ["probes", "members", "pumps"]

_OPTIONS = 32  # strings kept per node
_PER_SEQUENCE = 64  # strings kept per concatenation
_MAX_REPEAT = 64  # longest run a repeat is expanded to
_MAX_PROBES = 2000

# Characters that tell common classes apart: ASCII letters of both cases, a
# digit, underscore, space, punctuation, a newline, an accented letter, an
# Arabic-Indic digit and a no-break space.
_POOL = "aZ0_ -.!\n\u00e9\u0663\u00a0x"

_CATEGORY_CHARS = {
    "DIGIT": "09\u0663",
    "NOT_DIGIT": "a !",
    "WORD": "aZ_5\u00e9",
    "NOT_WORD": "! -",
    "SPACE": " \t\n\u00a0",
    "NOT_SPACE": "a0",
}


def _name(op: object) -> str:
    return getattr(op, "name", str(op))


def _category(category: object) -> str:
    # CATEGORY_UNI_DIGIT, CATEGORY_LOC_WORD and so on reduce to DIGIT and WORD.
    return _name(category).replace("CATEGORY_", "").replace("UNI_", "").replace("LOC_", "")


def _in_category(char: str, category: str) -> bool:
    if category.endswith("DIGIT"):
        inside = unicodedata.category(char) == "Nd"
    elif category.endswith("WORD"):
        inside = char.isalnum() or char == "_"
    else:
        inside = char.isspace()
    return inside != category.startswith("NOT_")


def _class(items: list) -> tuple[list[str], list[str]]:
    """Characters inside and just outside a character class."""
    negated = bool(items) and _name(items[0][0]) == "NEGATE"
    tests = []
    named: list[str] = []
    edges: list[str] = []
    for op, av in items:
        kind = _name(op)
        if kind == "LITERAL":
            literal = chr(av)
            named.append(literal)
            tests.append(lambda ch, c=literal: ch == c)
        elif kind == "RANGE":
            low, high = av
            named += [chr(low), chr(high), chr((low + high) // 2)]
            edges += [chr(code) for code in (low - 1, high + 1) if 0 <= code <= 0x10FFFF]
            tests.append(lambda ch, lo=low, hi=high: lo <= ord(ch) <= hi)
        elif kind == "CATEGORY":
            category = _category(av)
            named += _CATEGORY_CHARS.get(category, "")
            tests.append(lambda ch, cat=category: _in_category(ch, cat))

    def inside(char: str) -> bool:
        return any(test(char) for test in tests) != negated

    candidates = list(dict.fromkeys(named + edges + list(_POOL)))
    return [ch for ch in candidates if inside(ch)], [ch for ch in candidates if not inside(ch)]


class _Walker:
    def __init__(self) -> None:
        self.groups: dict[int, str] = {}
        self.outside: list[str] = []
        self.pumps: list[tuple[str, str]] = []

    def sequence(self, items: Iterable, prefix: str = "") -> list[str]:
        """Members of a concatenation, varying one item at a time from a base."""
        items = list(items)
        options: list[list[str]] = []
        for op, av in items:
            base = prefix + "".join(option[0] for option in options)
            options.append(self.item(op, av, base) or [""])
        base = [option[0] for option in options]
        results = ["".join(base)]
        # Round robin over positions, so a long pattern still varies its last item.
        for rank in range(1, max(map(len, options), default=1)):
            for index, option in enumerate(options):
                if rank < len(option):
                    results.append("".join(base[:index] + [option[rank]] + base[index + 1 :]))
                    if len(results) >= _PER_SEQUENCE:
                        return list(dict.fromkeys(results))
        return list(dict.fromkeys(results))

    def item(self, op: object, av, prefix: str) -> list[str]:
        kind = _name(op)
        if kind == "LITERAL":
            return [chr(av)]
        if kind == "NOT_LITERAL":
            return [next(ch for ch in _POOL if ord(ch) != av)]
        if kind == "ANY":
            return ["a", "\u00e9"]
        if kind == "IN":
            inside, outside = _class(av)
            self.outside += outside
            return inside[:_OPTIONS]
        if kind == "BRANCH":
            branches = [self.sequence(branch, prefix) for branch in av[1]]
            firsts = [branch[0] for branch in branches]
            rest = [option for branch in branches for option in branch[1:]]
            return list(dict.fromkeys(firsts + rest))[:_OPTIONS]
        if kind == "SUBPATTERN":
            group, body = av[0], av[-1]
            options = self.sequence(body, prefix)
            if group is not None:
                self.groups[group] = options[0]
            return options[:_OPTIONS]
        if kind == "ATOMIC_GROUP":
            return self.sequence(av, prefix)[:_OPTIONS]
        if kind in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            return self.repeat(av, prefix)
        if kind == "GROUPREF":
            return [self.groups.get(av, "")]
        if kind == "GROUPREF_EXISTS":
            yes = self.sequence(av[1], prefix)
            no = self.sequence(av[2], prefix) if av[2] is not None else [""]
            return list(dict.fromkeys(yes[:3] + no[:3]))
        if kind in ("ASSERT", "ASSERT_NOT"):
            self.sequence(av[1], prefix)  # collect its classes and pumps
            return [""]
        return [""]  # anchors and anything zero-width

    def repeat(self, av, prefix: str) -> list[str]:
        low, high, body = av
        bodies = [option for option in self.sequence(body, prefix) if option] or [""]
        unbounded = high == _c.MAXREPEAT
        if unbounded or high > 1:
            self.pumps += [(prefix, option) for option in bodies[:3]]
        counts = [low, low + 1, low + 2] if unbounded else [low, min(low + 1, high), high]
        counts = sorted({min(count, max(low, _MAX_REPEAT)) for count in counts})
        if counts[0] == 0 and len(counts) > 1:
            # An optional part starts present, so a later one-character swap
            # can reach it; the empty choice is still tried as a variant.
            counts = counts[1:] + [0]
        options = [bodies[0] * count for count in counts]
        if max(counts) >= 1:
            # Every other body once, so each character a class allows gets tried.
            lead = bodies[0] * max(low - 1, 0)
            options += [lead + alternative for alternative in bodies[1:]]
        return list(dict.fromkeys(options))[:_OPTIONS]


def _parse(pattern: str):
    try:
        return _p.parse(pattern)
    except Exception:  # not Python syntax: other engines' patterns land here
        return None


def members(pattern: str) -> list[str]:
    """Strings the pattern is expected to match, shortest first."""
    tree = _parse(pattern)
    if tree is None:
        return []
    return sorted(set(_Walker().sequence(tree)), key=lambda s: (len(s), s))


def pumps(pattern: str) -> list[tuple[str, str]]:
    """(prefix, body) pairs: text that reaches a repeat, and one pass through it."""
    tree = _parse(pattern)
    if tree is None:
        return []
    walker = _Walker()
    walker.sequence(tree)
    return list(dict.fromkeys(walker.pumps))


def _interleave(lists: list[list[str]]) -> list[str]:
    """The first item of each list, then the second of each, and so on."""
    longest = max((len(items) for items in lists), default=0)
    return [items[i] for i in range(longest) for items in lists if i < len(items)]


def _near_misses(seed: str, swaps: list[str]) -> list[str]:
    out = [seed + "\n", "\n" + seed, seed + "x", "x" + seed, seed.swapcase()]
    for index in range(min(len(seed), 12)):
        out.append(seed[:index] + seed[index + 1 :])
        out.append(seed[:index] + seed[index] + seed[index:])
        out += [seed[:index] + swap + seed[index + 1 :] for swap in swaps]
    return out


def probes(
    patterns: Iterable[str], examples: Iterable[str] = (), *, ascii: bool = False
) -> list[str]:
    """Members and near misses of every pattern, plus the examples, shortest first."""
    examples = list(examples)
    per_pattern: list[list[str]] = []
    swaps: list[str] = []
    for pattern in patterns:
        tree = _parse(pattern)
        if tree is None:
            continue
        walker = _Walker()
        members = walker.sequence(tree)
        if tree.state.flags & _c.SRE_FLAG_IGNORECASE:
            members += [member.swapcase() for member in members]
        per_pattern.append(members)
        swaps += walker.outside
    swaps = list(dict.fromkeys(swaps[:6] + ["\u0663", "\u00e9", "!", "a", "0"]))

    # Examples first, then the patterns' members taken in turn, so that with two
    # patterns both get mutated, not just the first one's.
    seeds = list(dict.fromkeys(["", *examples, *_interleave(per_pattern)]))
    kept = set(seeds)
    # Each seed's near misses in turn, so the budget is shared between seeds and
    # each keeps its first edits (a trailing newline, a leading one, ...) rather
    # than the cap dropping every longer string.
    misses = [
        [miss for miss in _near_misses(seed, swaps) if miss not in kept] for seed in seeds[:60]
    ]
    extra = list(dict.fromkeys(_interleave(misses)))[: max(0, _MAX_PROBES - len(kept))]
    result = sorted(kept | set(extra), key=lambda s: (len(s), s))
    if ascii:
        result = [text for text in result if text.isascii()]
    return result
