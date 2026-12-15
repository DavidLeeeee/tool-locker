# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may contain breaking changes.

## [Unreleased]

## [1.0.0rc1] - 2026-12-15

Release candidate for 1.0.0 (install with `pip install --pre`).

### Security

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

[Unreleased]: https://github.com/DavidLeeeee/tool-locker/compare/v1.0.0rc1...HEAD
[1.0.0rc1]: https://github.com/DavidLeeeee/tool-locker/compare/v0.1.0...v1.0.0rc1
[0.1.0]: https://github.com/DavidLeeeee/tool-locker/releases/tag/v0.1.0
