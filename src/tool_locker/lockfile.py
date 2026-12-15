"""``tools.lock``: the approved definition of every tool, and comparing tools against it."""

from __future__ import annotations

import difflib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tool_locker._version import __version__
from tool_locker.definition import CANONICALIZATION, DefinitionError, canonical_definition, definition_hash

LOCK_VERSION = 2
"""Lockfile format. Version 2 records ``canonicalization``; version 1 files (canonical form 1) still load."""


class LockfileError(ValueError):
    """The lockfile is missing, malformed, or was edited by hand inconsistently."""


@dataclass(frozen=True, slots=True)
class Entry:
    hash: str
    definition: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Change:
    """A tool whose definition differs from the locked one."""

    name: str
    locked: Mapping[str, Any]
    current: Mapping[str, Any]

    def diff(self) -> str:
        """Unified diff; hidden characters show as ``\\uXXXX`` escapes."""

        def text(d: Mapping[str, Any]) -> list[str]:
            return json.dumps(d, indent=2, sort_keys=True, ensure_ascii=True).splitlines(keepends=True)

        lines = difflib.unified_diff(text(self.locked), text(self.current), "locked", "current", n=2)
        return "".join(lines)


@dataclass(slots=True)
class Report:
    """Result of comparing tools with the lockfile."""

    unchanged: list[str] = field(default_factory=list)
    changed: list[Change] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when every tool is locked and unchanged (removed tools do not count)."""
        return not self.changed and not self.new


def load_tools(data: object, *, version: int = CANONICALIZATION) -> list[dict[str, Any]]:
    """Canonical definitions from a tools/list result, a JSON-RPC response, a list, or tool objects."""
    if isinstance(data, Mapping):
        inner = data.get("result", data)
        tools = inner.get("tools") if isinstance(inner, Mapping) else None
        if not isinstance(tools, list):
            raise DefinitionError('expected a list of tools, or an object with a "tools" list')
        data = tools
    if isinstance(data, str | bytes) or not isinstance(data, Iterable):
        raise DefinitionError("expected a list of tools")
    definitions = [canonical_definition(t, version=version) for t in data]
    names = [d["name"] for d in definitions]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise DefinitionError(f"duplicate tool names: {duplicates}")
    return definitions


class Lockfile:
    """The locked tools. ``Lockfile.load(path)`` / ``Lockfile.from_tools(tools)`` / ``lock.save(path)``."""

    def __init__(self, entries: Mapping[str, Entry] | None = None, *, canonicalization: int = CANONICALIZATION) -> None:
        self.entries: dict[str, Entry] = dict(entries or {})
        self.canonicalization = canonicalization
        """The canonical form the entries were written in; tools are compared in the same form."""

    @classmethod
    def from_tools(cls, tools: Iterable[object]) -> Lockfile:
        definitions = load_tools(list(tools))
        return cls({d["name"]: Entry(definition_hash(d), d) for d in definitions})

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Lockfile:
        file = Path(path)
        if not file.exists():
            raise LockfileError(f"{file} not found; create it with `tool-locker lock tools.json --lock {file}`")
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise LockfileError(f"{file} is not valid JSON") from exc
        if not isinstance(data, Mapping) or data.get("version") not in (1, LOCK_VERSION):
            raise LockfileError(f"{file}: unsupported lockfile (version 1 or {LOCK_VERSION} expected)")
        form = 1 if data["version"] == 1 else data.get("canonicalization")
        if form not in (1, CANONICALIZATION):
            raise LockfileError(
                f"{file}: canonical form {form!r} is unknown to tool-locker {__version__}; upgrade tool-locker"
            )
        tools = data.get("tools")
        if not isinstance(tools, Mapping):
            raise LockfileError(f'{file}: "tools" must be an object')
        entries = {}
        for name, entry in tools.items():
            if not isinstance(entry, Mapping) or not isinstance(entry.get("definition"), Mapping):
                raise LockfileError(f"{file}: entry {name!r} needs hash and definition")
            definition = dict(entry["definition"])
            digest = definition_hash(definition)
            if entry.get("hash") != digest or definition.get("name") != name:
                raise LockfileError(f"{file}: entry {name!r} does not match its hash (edited by hand?)")
            entries[name] = Entry(digest, definition)
        return cls(entries, canonicalization=form)

    def to_json(self) -> dict[str, Any]:
        return {
            "version": LOCK_VERSION,
            "canonicalization": self.canonicalization,
            "generated_by": f"tool-locker {__version__}",
            "tools": {name: {"hash": e.hash, "definition": e.definition} for name, e in sorted(self.entries.items())},
        }

    def save(self, path: str | os.PathLike[str]) -> None:
        text = json.dumps(self.to_json(), indent=2, sort_keys=True, ensure_ascii=True) + "\n"
        target = Path(path)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, target)  # atomic: a crash never leaves a half-written lockfile

    def compare(self, tools: Iterable[object]) -> Report:
        report = Report()
        current = {d["name"]: d for d in load_tools(list(tools), version=self.canonicalization)}
        for name, definition in current.items():
            entry = self.entries.get(name)
            if entry is None:
                report.new.append(name)
            elif entry.hash == definition_hash(definition):
                report.unchanged.append(name)
            else:
                report.changed.append(Change(name, entry.definition, definition))
        report.removed = sorted(set(self.entries) - set(current))
        return report
