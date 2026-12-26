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

_OPTIONS = 64  # strings kept per node
_PER_SEQUENCE = 256  # strings kept per concatenation
_MAX_REPEAT = 64  # longest run a repeat is expanded to
_MAX_PROBES = 5000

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


def _class(items: list, alphabet: str = "") -> tuple[list[str], list[str]]:
    """Characters inside and just outside a character class.

    alphabet: characters the patterns are written with, which are the likeliest
    to be in one pattern's class and not in the other's.
    """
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
            named += [chr(code) for code in (low + 1, high - 1) if low < code < high]
            edges += [chr(code) for code in (low - 1, high + 1) if 0 <= code <= 0x10FFFF]
            tests.append(lambda ch, lo=low, hi=high: lo <= ord(ch) <= hi)
        elif kind == "CATEGORY":
            category = _category(av)
            named += _CATEGORY_CHARS.get(category, "")
            tests.append(lambda ch, cat=category: _in_category(ch, cat))

    def inside(char: str) -> bool:
        return any(test(char) for test in tests) != negated

    candidates = list(dict.fromkeys(named + edges + list(_POOL)))
    members = [ch for ch in dict.fromkeys(candidates + list(alphabet)) if inside(ch)]
    return members, [ch for ch in candidates if not inside(ch)]


class _Walker:
    def __init__(
        self, minimal: bool = False, last_branch: bool = False, probing: bool = False
    ) -> None:
        # Each walk varies one part at a time from a base member, so different bases
        # reach different strings. minimal: optional parts start absent and repeats
        # at their minimum. last_branch: an alternation starts from its last branch.
        # probing: also produce strings that are not meant to be members (one
        # repeat too few or too many, a lookahead's text spliced in).
        self.minimal = minimal
        self.last_branch = last_branch
        self.probing = probing
        self.groups: dict[int, str] = {}
        self.outside: list[str] = []
        self.alphabet = ""
        self.pumps: list[tuple[str, str]] = []
        self.extra: list[str] = []  # lookaround bodies and what satisfies lookaheads

    def sequence(self, items: Iterable, prefix: str = "") -> list[str]:
        """Members of a concatenation, varying one item at a time from a base."""
        items = list(items)
        options: list[list[str]] = []
        for op, av in items:
            base = prefix + "".join(option[0] for option in options)
            options.append(self.item(op, av, base) or [""])
        base = [option[0] for option in options]
        # A backreference repeats whatever its group matched, so when a group's
        # option changes, the references to it in this sequence follow.
        refs = {
            av[0]: [i for i, (o, v) in enumerate(items) if _name(o) == "GROUPREF" and v == av[0]]
            for op, av in items
            if _name(op) == "SUBPATTERN" and av[0] is not None
        }
        group_at = {
            i: av[0]
            for i, (op, av) in enumerate(items)
            if _name(op) == "SUBPATTERN" and av[0] in refs
        }
        ahead = [
            options[i][1]
            for i, (op, av) in enumerate(items)
            if _name(op) == "ASSERT" and av[0] == 1 and len(options[i]) > 1
        ]
        if ahead:
            # Text that satisfies every lookahead here, before and after the rest.
            joined = "".join(ahead)
            rest = "".join(base)
            self.extra += [joined, joined + rest, rest + joined]
        results = ["".join(base)]
        # Round robin over positions, so a long pattern still varies its last item.
        for rank in range(1, max(map(len, options), default=1)):
            for index, option in enumerate(options):
                if rank < len(option):
                    varied = base[:index] + [option[rank]] + base[index + 1 :]
                    for ref in refs.get(group_at.get(index), []):
                        varied[ref] = option[rank]
                    results.append("".join(varied))
                    if len(results) >= _PER_SEQUENCE:
                        return list(dict.fromkeys(results))
        return list(dict.fromkeys(results))

    def item(self, op: object, av, prefix: str) -> list[str]:
        kind = _name(op)
        if kind == "LITERAL":
            return [chr(av)]
        if kind == "NOT_LITERAL":
            # [^x] parses to this: every pool or pattern character but x.
            return list(dict.fromkeys(ch for ch in _POOL + self.alphabet if ord(ch) != av))
        if kind == "ANY":
            return ["a", "\u00e9", "\n"] if self.probing else ["a", "\u00e9"]
        if kind == "IN":
            inside, outside = _class(av, self.alphabet)
            self.outside += outside
            return inside[:_OPTIONS]
        if kind == "BRANCH":
            branches = [self.sequence(branch, prefix) for branch in av[1]]
            if self.last_branch:
                branches.reverse()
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
            body = self.sequence(av[1], prefix)  # also collects its classes and pumps
            self.extra += body[:_OPTIONS]
            # Zero-width, but the sequence keeps the body's first member as a hint
            # for what the text after it must look like.
            hint = self.probing and kind == "ASSERT" and av[0] == 1
            return ["", *body[:1]] if hint else [""]
        return [""]  # anchors and anything zero-width

    def repeat(self, av, prefix: str) -> list[str]:
        low, high, body = av
        bodies = [option for option in self.sequence(body, prefix) if option] or [""]
        unbounded = high == _c.MAXREPEAT
        if unbounded or high > 1:
            self.pumps += [(prefix, option) for option in bodies[:3]]
        # A long run for an unbounded repeat, so a bounded rewrite such as {2,9}
        # for {2,} shows; the boundary probes below sit just outside the limits.
        counts = [low, low + 1, low + 2, low + 10] if unbounded else [low, min(low + 1, high), high]
        counts = sorted({min(count, max(low, _MAX_REPEAT)) for count in counts})
        if counts[0] == 0 and len(counts) > 1 and not self.minimal:
            # An optional part starts present, so a later one-character swap
            # can reach it; the empty choice is still tried as a variant.
            counts = counts[1:] + [0]
        options = [bodies[0] * count for count in counts]
        # One repeat too few and one too many: not members, but where an
        # off-by-one edit to the bounds shows.
        outside = [low - 1] if low > 0 and self.probing else []
        if self.probing and not unbounded and high + 1 <= _MAX_REPEAT:
            outside.append(high + 1)
        if max(counts) >= 1:
            # Every other body once, so each character a class allows gets tried.
            lead = bodies[0] * max(low - 1, 0)
            options += [lead + alternative for alternative in bodies[1:]]
        options = options[: _OPTIONS - len(outside)] + [bodies[0] * count for count in outside]
        return list(dict.fromkeys(options))


def _parse(pattern: str):
    try:
        return _p.parse(pattern)
    except Exception:  # not Python syntax: other engines' patterns land here
        return None


UNREADABLE = "its syntax is not Python's, so regexbench cannot build strings from it"


def parses(pattern: str) -> bool:
    """Whether Python's parser reads the pattern, so strings can be built from it."""
    return _parse(pattern) is not None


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
    # Twice in a row: where a greedy repeat runs on to the second ending and a lazy one stops.
    out = [seed + "\n", "\n" + seed, seed + "x", "x" + seed, seed.swapcase(), seed + seed]
    for index in range(min(len(seed), 12)):
        out.append(seed[:index] + seed[index + 1 :])
        out.append(seed[:index] + seed[index] + seed[index:])
        if seed[index].swapcase() != seed[index]:
            out.append(seed[:index] + seed[index].swapcase() + seed[index + 1 :])
        out += [seed[:index] + swap + seed[index + 1 :] for swap in swaps]
    return out


def probes(patterns: Iterable[str], examples: Iterable[str] = ()) -> list[str]:
    """Members and near misses of every pattern, plus the examples, shortest first."""
    examples = list(examples)
    patterns = list(patterns)
    alphabet = "".join(dict.fromkeys("".join(patterns)))[:32]
    per_pattern: list[list[str]] = []
    swaps: list[str] = []
    folds: list[str] = []
    for pattern in patterns:
        tree = _parse(pattern)
        if tree is None:
            continue
        walkers = [
            _Walker(probing=True),
            _Walker(minimal=True, probing=True),
            _Walker(last_branch=True, probing=True),
        ]
        for each in walkers:
            each.alphabet = alphabet
        members = _interleave([walker.sequence(tree) for walker in walkers])
        members += [text for walker in walkers for text in walker.extra]
        walker = walkers[0]
        if tree.state.flags & _c.SRE_FLAG_IGNORECASE:
            members += [member.swapcase() for member in members]
            # Letters that Unicode case folding ties to ASCII ones: dotless i,
            # dotted capital I, long s and the Kelvin sign.
            folds += ["\u0131", "\u0130", "\u017f", "\u212a"]
        per_pattern.append(list(dict.fromkeys(members)))
        swaps += walker.outside
    swaps = list(dict.fromkeys(swaps))[:16]
    swaps = list(dict.fromkeys(swaps + ["\u0663", "\u00e9", "!", "a", "0"] + folds))

    # Examples first, then the patterns' members taken in turn, so that with two
    # patterns both get mutated, not just the first one's.
    seeds = list(dict.fromkeys(["", *examples, *_interleave(per_pattern)]))
    kept = set(seeds)
    # Each seed's near misses in turn, so the budget is shared between seeds and
    # each keeps its first edits (a trailing newline, a leading one, ...) rather
    # than the cap dropping every longer string.
    misses = [
        [miss for miss in _near_misses(seed, swaps) if miss not in kept] for seed in seeds[:150]
    ]
    extra = list(dict.fromkeys(_interleave(misses)))[: max(0, _MAX_PROBES - len(kept))]
    return sorted(kept | set(extra), key=lambda s: (len(s), s))
