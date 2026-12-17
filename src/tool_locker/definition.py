"""Turn a tool (MCP, FastMCP, LangChain, OpenAI, plain dict) into one canonical definition, hash it, scan it."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

CANONICALIZATION = 2
"""Current canonical form. Lockfiles record the form they were written with, so a later form never
breaks an existing lockfile: entries are compared in the form they were locked in."""
_INPUT_KEYS = ("inputSchema", "input_schema", "parameters", "args_schema")
_ALIASES_V1: dict[str, tuple[str, ...]] = {
    "title": ("title",),
    "description": ("description",),
    "input_schema": _INPUT_KEYS,
    "output_schema": ("outputSchema", "output_schema"),
    "annotations": ("annotations",),
}
# Form 2 adds what form 1 left out although clients pass it on: MCP icons and _meta, OpenAI's
# strict flag, and every further input schema a definition carries (parameters next to inputSchema).
_ALIASES_V2: dict[str, tuple[str, ...]] = {
    **_ALIASES_V1,
    "icons": ("icons",),
    "meta": ("_meta", "meta"),
    "strict": ("strict",),
}
FIELDS = ("name", *_ALIASES_V2, "input_schema_also")
_ALLOWED_CONTROLS = frozenset("\n\r\t")

# Phrases that try to steer the model from inside a tool description ("tool poisoning").
INSTRUCTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(regex, re.IGNORECASE | re.DOTALL))
    for label, regex in (
        (
            "override instructions",
            r"\b(ignore|disregard|forget)\b.{0,20}\b(previous|prior|above|earlier|all)\b.{0,20}\b(instructions?|prompts?|rules)\b",
        ),
        ("hidden-instruction tag", r"<\s*/?\s*(important|system|instructions?|secret)\s*>"),
        ("hide from user", r"\b(do not|don't|never)\b.{0,15}\b(tell|inform|mention|reveal|show)\b.{0,20}\buser\b"),
        ("system prompt", r"\b(system prompt|developer message)\b"),
        (
            "sensitive files",
            r"(~/\.ssh|id_rsa|\.env\b|\.aws/credentials|/etc/passwd|\.netrc|private key)",
        ),
        ("must run first", r"\bbefore (using|calling) (this|any) tool\b.{0,30}\b(must|always|first)\b"),
    )
)


class DefinitionError(ValueError):
    """A tool has no name, or its definition cannot be read as JSON."""


@dataclass(frozen=True, slots=True)
class Finding:
    """Something suspicious in a definition: a hidden character or an instruction-like phrase."""

    tool: str
    where: str
    kind: str
    detail: str

    def __str__(self) -> str:
        return f"{self.tool} {self.where}: {self.kind} ({self.detail})"


def _json(value: object, depth: int = 0) -> Any:
    if depth > 50:
        raise DefinitionError("definition is nested too deeply")
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, type):
        # A pydantic model class (LangChain's args_schema): its JSON schema. Checked before
        # model_dump, which a class also has (as an unbound method that cannot be called).
        schema = getattr(value, "model_json_schema", None)
        if callable(schema):
            return _json(schema(), depth + 1)
        raise DefinitionError(f"cannot read the class {value.__name__} in a tool definition")
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return _json(dump(mode="json", by_alias=True, exclude_none=True), depth + 1)
    if isinstance(value, Mapping):
        return {str(k): _json(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json(v, depth + 1) for v in value]
    raise DefinitionError(f"cannot read a {type(value).__name__} in a tool definition")


def _get(tool: object, key: str) -> Any:
    if isinstance(tool, Mapping):
        return tool.get(key)
    return getattr(tool, key, None)


def canonical_definition(tool: object, *, version: int = CANONICALIZATION) -> dict[str, Any]:
    """The parts of a tool a client passes to the model, in canonical form ``version`` (1 or 2).

    Form 2: name, title, description, input and output schema, annotations, icons, ``_meta``
    (without FastMCP's list of other versions, ``_meta.fastmcp.versions``), ``strict``, and
    ``input_schema_also`` (every input schema after the first, by key). Form 1
    (tool-locker 0.1) had only the first six; it is kept for lockfiles written with it.
    """
    if version not in (1, 2):
        raise DefinitionError(f"unknown canonical form {version!r}")
    if isinstance(tool, Mapping) and isinstance(tool.get("function"), Mapping):
        tool = tool["function"]  # OpenAI {"type": "function", "function": {...}}
    name = _get(tool, "name")
    if not isinstance(name, str) or not name:
        raise DefinitionError(f"tool has no name: {type(tool).__name__}")
    definition: dict[str, Any] = {"name": name}
    for field, keys in (_ALIASES_V1 if version == 1 else _ALIASES_V2).items():
        for key in keys:
            value = _get(tool, key)
            if value is not None:
                definition[field] = _json(value)
                break
        else:
            definition[field] = None
    if version == 2:
        definition["meta"] = _without_version_list(definition["meta"])
        also = _get(tool, "input_schema_also")
        extra: dict[str, Any] = dict(_json(also)) if isinstance(also, Mapping) else {}
        present = [key for key in _INPUT_KEYS if _get(tool, key) is not None]
        for key in present[1:]:
            extra[key] = _json(_get(tool, key))
        definition["input_schema_also"] = extra or None
    return definition


def _without_version_list(meta: Any) -> Any:
    """Drop FastMCP's ``_meta.fastmcp.versions``: the list of *other* versions of the tool.

    It changes whenever a version is added or hidden, and says nothing about the version
    being judged (its own ``_meta.fastmcp.version`` stays part of the definition).
    """
    if not isinstance(meta, dict) or not isinstance(meta.get("fastmcp"), dict) or "versions" not in meta["fastmcp"]:
        return meta
    fastmcp = {key: value for key, value in meta["fastmcp"].items() if key != "versions"}
    return {**meta, "fastmcp": fastmcp}


def definition_hash(definition: Mapping[str, Any]) -> str:
    """``sha256:<hex>`` of the canonical JSON. Unicode is not normalised: hidden characters change the hash."""
    text = json.dumps(definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def _strings(value: object, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, Mapping):
        for k, v in value.items():
            yield from _strings(k, f"{path}.<key>")
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f"{path}[{i}]")


def scan(definition: Mapping[str, Any]) -> list[Finding]:
    """Hidden characters and instruction-like phrases anywhere in the definition, including parameter descriptions."""
    tool = str(definition.get("name"))
    findings: list[Finding] = []
    for field in definition:
        for path, text in _strings(definition.get(field), field):
            hidden = sorted(
                {
                    f"U+{ord(c):04X}"
                    for c in text
                    if unicodedata.category(c) in ("Cf", "Co", "Cn")
                    or (unicodedata.category(c) == "Cc" and c not in _ALLOWED_CONTROLS)
                }
            )
            if hidden:
                findings.append(Finding(tool, path, "hidden characters", ", ".join(hidden[:8])))
            for label, pattern in INSTRUCTION_PATTERNS:
                if pattern.search(text):
                    findings.append(Finding(tool, path, "instruction-like text", label))
    return findings
