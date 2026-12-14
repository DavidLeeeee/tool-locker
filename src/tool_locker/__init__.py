"""tool-locker: pin AI agent tool definitions in a lockfile and block changed tools. Zero dependencies."""

from tool_locker._version import __version__
from tool_locker.definition import (
    DefinitionError,
    Finding,
    canonical_definition,
    definition_hash,
    scan,
)
from tool_locker.gate import ToolChanged, ToolLocker
from tool_locker.lockfile import Change, Entry, Lockfile, LockfileError, Report, load_tools

__all__ = [
    "Change",
    "DefinitionError",
    "Entry",
    "Finding",
    "Lockfile",
    "LockfileError",
    "Report",
    "ToolChanged",
    "ToolLocker",
    "__version__",
    "canonical_definition",
    "definition_hash",
    "load_tools",
    "scan",
]
