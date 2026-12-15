"""ToolLocker: a gate that hides and blocks tools whose definition is not the locked one."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from tool_locker.definition import DefinitionError, canonical_definition, definition_hash
from tool_locker.lockfile import Change, Lockfile, Report

logger = logging.getLogger("tool_locker")
OnNew = Literal["deny", "allow"]
OnUnverified = Literal["deny", "allow"]
_SECTION_KEYS = frozenset({"lockfile", "on_new", "on_unverified"})


class ToolChanged(Exception):
    """Raised by :meth:`ToolLocker.check_tools` when tools differ from the lockfile."""

    def __init__(self, report: Report) -> None:
        parts = [f"changed: {', '.join(c.name for c in report.changed)}"] if report.changed else []
        if report.new:
            parts.append(f"not locked: {', '.join(report.new)}")
        super().__init__("; ".join(parts))
        self.report = report


def _version(definition: Mapping[str, Any]) -> object:
    """The tool version a definition names (FastMCP's ``_meta.fastmcp.version``), or ``None``."""
    meta = definition.get("meta")
    fastmcp = meta.get("fastmcp") if isinstance(meta, Mapping) else None
    return fastmcp.get("version") if isinstance(fastmcp, Mapping) else None


class ToolLocker:
    """Pins tool definitions (``tools.lock``) against rug pulls and tool poisoning.

    * **List phase:** each tool's definition (``ctx.meta["tool"]``) is hashed and
      compared with the lock. A changed tool is hidden.
    * **Call phase:** when the adapter passes the tool object (tooljigi 1.0 adapters do), it
      is compared again right before the call. Otherwise the result of the list phase decides,
      and a tool never verified in this process is denied (``tool_definition_unverified``)
      unless ``on_unverified="allow"``.

    A tool seen changed stays hidden and blocked, even if it looks clean again later (a server
    can flip a definition back and forth): a person reviews the change, runs
    ``tool-locker update``, and calls :meth:`reload`. Tools not in the lock are denied unless
    ``on_new="allow"``.
    """

    name = "locker"
    config_section = "locker"

    def __init__(
        self,
        lock: Lockfile | str | os.PathLike[str],
        *,
        on_new: OnNew = "deny",
        on_unverified: OnUnverified = "deny",
    ) -> None:
        if on_new not in ("deny", "allow"):
            raise ValueError(f"on_new must be 'deny' or 'allow', got {on_new!r}")
        if on_unverified not in ("deny", "allow"):
            raise ValueError(f"on_unverified must be 'deny' or 'allow', got {on_unverified!r}")
        self._path = None if isinstance(lock, Lockfile) else os.fspath(lock)
        self.lock = lock if isinstance(lock, Lockfile) else Lockfile.load(lock)
        self.on_new: OnNew = on_new
        self.on_unverified: OnUnverified = on_unverified
        self._changed: dict[str, bool] = {}
        self._mutex = threading.Lock()

    @classmethod
    def from_config(cls, section: Mapping[str, Any]) -> ToolLocker:
        """``[locker]`` in tooljigi.toml: ``lockfile`` (required) and ``on_new``."""
        unknown = sorted(set(section) - _SECTION_KEYS)
        if unknown:
            raise ValueError(f"[locker]: unknown key(s) {unknown}; known: {sorted(_SECTION_KEYS)}")
        path = section.get("lockfile")
        if not isinstance(path, str) or not path:
            raise ValueError('[locker]: lockfile is required, e.g. lockfile = "tools.lock"')
        return cls(path, on_new=section.get("on_new", "deny"), on_unverified=section.get("on_unverified", "deny"))

    def reload(self) -> None:
        """Read the lockfile again (after ``tool-locker update``) and forget every change seen so far."""
        if self._path is None:
            raise ValueError("this locker was given a Lockfile object, not a file: nothing to reload")
        lock = Lockfile.load(self._path)
        with self._mutex:
            self.lock = lock
            self._changed.clear()

    # ------------------------------------------------------------------- gate

    def _verify_one(self, name: str, tool: object) -> str | None:
        """Compare one tool object with its locked entry; return a deny reason or None."""
        entry = self.lock.entries[name]
        try:
            definition = canonical_definition(tool, version=self.lock.canonicalization)
        except DefinitionError:
            logger.warning("tool_locker: cannot read the definition of %r", name)
            with self._mutex:
                self._changed[name] = True
            return "tool_definition_unreadable"
        changed = definition_hash(definition) != entry.hash
        if changed and _version(definition) != _version(entry.definition):
            # Another version of the tool (FastMCP serves several under one name): not the locked
            # one, so denied, but not a change of the locked definition - no lockout for everyone.
            logger.warning("tool_locker: %r version %r is not the locked version", name, _version(definition))
            return "tool_version_not_locked"
        with self._mutex:
            # A change is remembered until a person re-approves it (update + reload); a clean
            # listing later does not clear it.
            self._changed[name] = self._changed.get(name, False) or changed
        if changed:
            logger.warning(
                "tool_locker: %r differs from the lockfile; run `tool-locker update` after review\n%s",
                name,
                Change(name, entry.definition, definition).diff(),
            )
            return "tool_definition_changed"
        return None

    def check(self, ctx: Any) -> dict[str, str] | None:
        """Gate contract: deny unlocked or changed tools; otherwise abstain."""
        name = str(getattr(ctx, "tool", ""))
        if name not in self.lock.entries:
            return {"verdict": "deny", "reason": "tool_not_locked"} if self.on_new == "deny" else None
        meta = getattr(ctx, "meta", None)
        tool = meta.get("tool") if isinstance(meta, Mapping) else None
        if tool is not None:  # compare the definition at hand, in the list and in the call phase
            reason = self._verify_one(name, tool)
            if reason:
                return {"verdict": "deny", "reason": reason}
        with self._mutex:
            seen = self._changed.get(name)
        if seen:  # changed once: blocked everywhere until a person re-approves (update + reload)
            return {"verdict": "deny", "reason": "tool_definition_changed"}
        if seen is None and tool is None and getattr(ctx, "phase", "call") == "call" and self.on_unverified == "deny":
            return {"verdict": "deny", "reason": "tool_definition_unverified"}
        return None

    # ------------------------------------------------------------ standalone

    def verify(self, tools: Iterable[object]) -> Report:
        """Compare tools with the lockfile and remember which ones changed."""
        report = self.lock.compare(tools)
        with self._mutex:
            for name in report.unchanged:
                self._changed.setdefault(name, False)
            for change in report.changed:
                self._changed[change.name] = True
        return report

    def filter(self, tools: Iterable[Any]) -> list[Any]:
        """Keep only tools that are locked and unchanged (and new ones when ``on_new="allow"``)."""
        kept = []
        for tool in tools:
            try:
                name = canonical_definition(tool)["name"]
            except DefinitionError:
                continue
            if name not in self.lock.entries:
                if self.on_new == "allow":
                    kept.append(tool)
            elif self._verify_one(name, tool) is None and not self._changed.get(name):
                kept.append(tool)
        return kept

    def check_tools(self, tools: Iterable[object]) -> Report:
        """Like :meth:`verify`, but raise :class:`ToolChanged` unless every tool is locked and unchanged."""
        report = self.verify(tools)
        if report.changed or (report.new and self.on_new == "deny"):
            raise ToolChanged(report)
        return report
