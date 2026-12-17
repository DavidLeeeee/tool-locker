# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may contain breaking changes.

## [Unreleased]

## [1.0.1] - 2026-12-16

### Fixed

- A LangChain tool (or any tool keeping its input schema as a pydantic model class, such as `args_schema`) could not be read: the class was mistaken for a model instance and `model_dump` failed, so the gate errored and every such tool was denied. A model class is now read as its JSON schema. This made tool-locker unusable with tooljigi's LangChain and LangGraph adapters, which pass the tool object.

## [1.0.0] - 2026-12-15

### Security

- With FastMCP, a call to another version of a locked tool latched the tool as changed, so any client
  could block a locked tool for everyone until `reload()`. Another version is now denied
  (`tool_version_not_locked`) without blocking the locked one.
- Canonical form 2 leaves out FastMCP's `_meta.fastmcp.versions` (the list of other versions), so a
  lock taken from `tools/list` matches the definition of the version that runs.
- A changed tool was caught only if a list phase had run first: a direct call went through. The call
  phase now compares the tool object (tooljigi 1.0 adapters pass it), and a call whose definition was
  never checked in this process is denied (`tool_definition_unverified`; `on_unverified = "allow"` keeps
  the old behaviour).
- A change, once seen, keeps the tool hidden and blocked until a person re-approves it
  (`tool-locker update`, then `ToolLocker.reload()`). A server showing the old definition again no
  longer unblocks it.
- The hash left out fields clients pass on to the model: MCP `icons` and `_meta`, OpenAI `strict`,
  and a second input schema (`parameters` next to `inputSchema`). A server could change them without
  the lock noticing. They are now part of the definition (canonical form 2).

### Added

- `ToolLocker.reload()` and the `on_unverified` option.
- `tools.lock` format 2 records its canonical form (`"canonicalization": 2`). Lockfiles from 0.1
  (format 1, form 1) still load and are compared in form 1; `tool-locker check` suggests
  `tool-locker update` to move them to form 2. `canonical_definition(tool, version=...)`.

### Changed

- README: the hash check on load catches inconsistent edits; it is not tamper protection (anyone who
  can write `tools.lock` can approve a tool). The README claimed otherwise.

### Fixed

- `tools.lock` is written atomically.

### Stability

From 1.0.0 this package follows Semantic Versioning; see "Stability" in the README. SECURITY.md: the previous minor release also gets security fixes for six months; deprecation and Python support rules are written down. Reason codes are part of the API.

## [0.1.0] - 2026-12-14

### Added

- Canonical definitions for MCP, FastMCP, LangChain, OpenAI-style and plain dict tools, hashed with SHA-256.
- `tools.lock` and the `tool-locker lock | check | update | scan` commands, with a readable diff.
- `ToolLocker` gate for tooljigi (`[locker]` section): hides tools whose definition changed and denies calls to
  them and to tools that are not locked.
- Scan for hidden characters (zero-width, bidi, tag characters) and instruction-like text in every string of a
  definition, including parameter descriptions.
- Standalone use: `verify()`, `filter()`, `check_tools()`.

[Unreleased]: https://github.com/DavidLeeeee/tool-locker/compare/v1.0.1...HEAD
[1.0.1]: https://github.com/DavidLeeeee/tool-locker/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/DavidLeeeee/tool-locker/compare/v0.1.0...v1.0.0
[0.1.0]: https://github.com/DavidLeeeee/tool-locker/releases/tag/v0.1.0
