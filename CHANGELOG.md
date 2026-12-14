# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may contain breaking changes.

## [Unreleased]

## [0.1.0] - 2026-12-14

### Added

- Canonical definitions for MCP, FastMCP, LangChain, OpenAI-style and plain dict tools, hashed with SHA-256.
- `tools.lock` and the `tool-locker lock | check | update | scan` commands, with a readable diff.
- `ToolLocker` gate for tooljigi (`[locker]` section): hides tools whose definition changed and denies calls to
  them and to tools that are not locked.
- Scan for hidden characters (zero-width, bidi, tag characters) and instruction-like text in every string of a
  definition, including parameter descriptions.
- Standalone use: `verify()`, `filter()`, `check_tools()`.

[Unreleased]: https://github.com/DavidLeeeee/tool-locker/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/DavidLeeeee/tool-locker/releases/tag/v0.1.0
