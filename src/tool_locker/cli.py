"""``tool-locker lock | check | update | scan``. Input: a JSON tools list (``-`` reads stdin)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from tool_locker._version import __version__
from tool_locker.definition import CANONICALIZATION, DefinitionError, scan
from tool_locker.lockfile import Lockfile, LockfileError, Report, load_tools


def _read(source: str) -> Any:
    text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    return json.loads(text)


def _warn_findings(definitions: list[dict[str, Any]]) -> int:
    count = 0
    for definition in definitions:
        for finding in scan(definition):
            print(f"WARN {finding}")
            count += 1
    return count


def _print_report(report: Report) -> None:
    for change in report.changed:
        print(f"CHANGED {change.name}")
        print(change.diff(), end="")
    for name in report.new:
        print(f"NEW     {name} (not in the lockfile)")
    for name in report.removed:
        print(f"REMOVED {name} (in the lockfile, not offered any more)")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tool-locker", description="Pin AI agent tool definitions in a lockfile.")
    parser.add_argument("--version", action="version", version=f"tool-locker {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("lock", "create the lockfile from a tools list"),
        ("check", "compare a tools list with the lockfile (exit 1 on changed or new tools)"),
        ("update", "re-approve changes: show them, then rewrite the lockfile"),
        ("scan", "look for hidden characters and instruction-like text (exit 1 if any)"),
    ):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("tools", help="JSON file with the tools (a tools/list result or a list); - for stdin")
        if name != "scan":
            cmd.add_argument("--lock", default="tools.lock", help="lockfile path (default: tools.lock)")
        if name == "lock":
            cmd.add_argument("--force", action="store_true", help="overwrite an existing lockfile")
            cmd.add_argument("--strict", action="store_true", help="refuse to lock when the scan finds anything")
        if name == "update":
            cmd.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    return parser


def main(argv: Sequence[str] | None = None, *, confirm: Callable[[str], str] = input) -> int:
    args = _parser().parse_args(argv)
    try:
        definitions = load_tools(_read(args.tools))
        if args.command == "scan":
            return 1 if _warn_findings(definitions) else 0
        lock_path = Path(args.lock)
        if args.command == "lock":
            if lock_path.exists() and not args.force:
                print(f"error: {lock_path} exists; use `tool-locker update` (or --force)", file=sys.stderr)
                return 2
            if _warn_findings(definitions) and args.strict:
                print("error: suspicious definitions; not locked (--strict)", file=sys.stderr)
                return 1
            Lockfile.from_tools(definitions).save(lock_path)
            print(f"locked {len(definitions)} tools in {lock_path}")
            return 0
        lock = Lockfile.load(lock_path)
        report = lock.compare(definitions)
        _print_report(report)
        outdated = lock.canonicalization < CANONICALIZATION
        if outdated:
            print(
                f"note: {lock_path} uses canonical form {lock.canonicalization}, which does not cover icons, "
                "_meta, strict or a second input schema; review and run `tool-locker update` to lock them too"
            )
        touched = {c.name for c in report.changed} | set(report.new)
        _warn_findings([d for d in definitions if d["name"] in touched])
        if args.command == "check":
            print("ok: every tool matches the lockfile" if report.ok else "lockfile check failed")
            return 0 if report.ok else 1
        if report.ok and not report.removed and not outdated:
            print("lockfile is up to date")
            return 0
        if not args.yes:
            if not sys.stdin.isatty() or args.tools == "-":
                print("error: pass --yes to update without a terminal", file=sys.stderr)
                return 1
            if confirm("Approve these tool definitions and update the lockfile? [y/N]: ").strip().lower() not in (
                "y",
                "yes",
            ):
                print("not updated")
                return 1
        Lockfile.from_tools(definitions).save(lock_path)
        print(f"updated {lock_path}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


__all__ = ["DefinitionError", "LockfileError", "main"]
