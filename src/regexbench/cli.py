"""Command line: check, compare, safety and engines.

Exit codes: 0 when nothing is wrong, 1 when something was found (a failed
string, a difference, a slow pattern), 2 when there is no answer (a pattern that
does not compile, an engine that is not installed, a compare that hung).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .check import check
from .compare import compare
from .engines import ENGINES, EngineUnavailable, resolve
from .safety import safety

_SHAPE = '{"match": [...], "reject": [...]}'


def _examples(path: str | None) -> tuple[list[str], list[str]]:
    if path is None:
        return [], []
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not JSON like {_SHAPE}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must hold a JSON object like {_SHAPE}")
    match, reject = data.get("match", []), data.get("reject", [])
    for texts in (match, reject):
        if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
            raise ValueError(f"{path}: 'match' and 'reject' must be lists of strings")
    return match, reject


def _check(args: argparse.Namespace) -> tuple[int, dict, str]:
    match, reject = _examples(args.examples)
    result = check(
        args.pattern,
        args.match + match,
        args.reject + reject,
        engine=args.engine,
        mode=args.mode,
        timeout=args.timeout,
    )
    data = {
        "ok": result.ok,
        "mode": args.mode,
        "total": result.total,
        "failures": [
            {
                "text": f.text,
                "expected": "match" if f.expected else "reject",
                "got": "error"
                if f.error is not None
                else "timeout"
                if f.got is None
                else "match"
                if f.got
                else "reject",
            }
            for f in result.failures
        ],
    }
    return 0 if result.ok else 1, data, result.summary()


def _compare(args: argparse.Namespace) -> tuple[int, dict, str]:
    match, reject = _examples(args.examples)
    result = compare(
        args.a,
        args.b,
        engine=args.engine,
        engine_b=args.engine_b,
        mode=args.mode,
        examples=match + reject,
        ascii=args.ascii,
        match_only=args.match_only,
        timeout=args.timeout,
        limit=args.limit,
    )
    data = {
        "different": result.different,
        "a": {"pattern": args.a, "engine": args.engine},
        "b": {"pattern": args.b, "engine": args.engine_b or args.engine},
        "mode": args.mode,
        "found": result.found,
        "tried": result.tried,
        "skipped": result.skipped,
        "differences": [
            {key: value for key, value in asdict(d).items() if value is not None}
            for d in result.differences
        ],
        "groups": result.groups,
        "timeouts": len(result.timeouts),
        "untried": result.untried,
        "inconclusive": result.inconclusive,
    }
    if args.a == args.b:
        labels = (args.engine, args.engine_b or args.engine)
    else:
        labels = (args.a, args.b)
    code = 1 if result.different else 2 if result.inconclusive else 0
    return code, data, result.summary(*labels)


def _safety(args: argparse.Namespace) -> tuple[int, dict, str]:
    result = safety(args.pattern, engine=args.engine, mode=args.mode, timeout=args.timeout)
    data = {
        "risk": result.risk,
        "mode": result.mode,
        "attack": result.attack,
        "timings": [{"length": n, "seconds": s} for n, s in result.timings],
    }
    return 0 if result.ok else 1, data, result.summary()


def _engines(args: argparse.Namespace) -> tuple[int, dict, str]:
    rows = []
    for engine in ENGINES.values():
        try:
            resolve(engine.name)
            installed = True
        except EngineUnavailable:
            installed = False
        rows.append({**asdict(engine), "installed": installed})
    lines = [
        f"{row['name']:8} {'installed' if row['installed'] else row['install']:34} "
        f"{row['description']}"
        for row in rows
    ]
    return 0, {"engines": rows}, "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="regexbench",
        description="Check, compare and safety-test regular expressions in real engines.",
    )
    parser.add_argument("--version", action="version", version=f"regexbench {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser, default_mode: str) -> None:
        sub.add_argument("--engine", default="python", help="engine to run (default: python)")
        modes = sub.add_mutually_exclusive_group()
        modes.add_argument(
            "--search",
            dest="mode",
            action="store_const",
            const="search",
            help="match anywhere in the string",
        )
        modes.add_argument(
            "--fullmatch",
            dest="mode",
            action="store_const",
            const="fullmatch",
            help="match the whole string",
        )
        sub.set_defaults(mode=default_mode)
        sub.add_argument(
            "--timeout", type=float, default=1.0, help="seconds allowed per string (default: 1)"
        )
        sub.add_argument("--json", action="store_true", help="print JSON")

    sub = commands.add_parser("check", help="does the pattern match what it should?")
    sub.add_argument("pattern")
    sub.add_argument(
        "-m",
        "--match",
        action="append",
        default=[],
        metavar="TEXT",
        help="a string the pattern should match (repeatable)",
    )
    sub.add_argument(
        "-r",
        "--reject",
        action="append",
        default=[],
        metavar="TEXT",
        help="a string the pattern should reject (repeatable)",
    )
    sub.add_argument(
        "--examples", metavar="FILE", help='JSON file: {"match": [...], "reject": [...]}'
    )
    common(sub, "fullmatch")
    sub.set_defaults(run=_check)

    sub = commands.add_parser("compare", help="do two patterns behave differently?")
    sub.add_argument("a")
    sub.add_argument("b")
    sub.add_argument("--engine-b", help="engine for the second pattern (default: same as --engine)")
    sub.add_argument("--examples", metavar="FILE", help="JSON file of extra strings to try")
    sub.add_argument("--ascii", action="store_true", help="skip non-ASCII strings")
    sub.add_argument(
        "--match-only",
        action="store_true",
        help="ignore what each pattern extracts; compare only whether it matches",
    )
    sub.add_argument("--limit", type=int, default=5, help="differences to show (default: 5)")
    common(sub, "fullmatch")
    sub.set_defaults(run=_compare)

    sub = commands.add_parser("safety", help="can the pattern hang?")
    sub.add_argument("pattern")
    common(sub, "search")
    sub.set_defaults(run=_safety)

    sub = commands.add_parser("engines", help="list engines and whether they are installed")
    sub.add_argument("--json", action="store_true", help="print JSON")
    sub.set_defaults(run=_engines)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        code, data, text = args.run(args)
    except (RuntimeError, ValueError, OSError) as exc:
        message = str(exc)
        if args.json:
            print(json.dumps({"error": message}))
        else:
            print(f"error: {message}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):  # a terminal that cannot print a character
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        print(json.dumps(data) if args.json else text)
    except BrokenPipeError:  # output piped into something that exited early
        sys.stderr.close()
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
