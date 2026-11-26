# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/).

## [Unreleased]

### Added

- Project scaffold: licence, contribution guide, code of conduct, security policy.
- Product requirements (`docs/prd.md`) and architecture (`docs/architecture.md`) for the literary mode.
- Package layout for the MCP server, engine, agent harness, canon store, voices, video and web interface.
- Canon store (`aftermath.canon`): SQLite schema for characters, relationships, facts, knowledge, threads, arcs, rounds, episodes, disagreements and events; the `what_knows` and `who_knows` queries; a `canon.jsonl` dump written after every change, from which `canon.db` can be rebuilt; universe folders with Markdown documents and YAML front matter; and git history per universe.

### Fixed

- `pip install -e .` failed because the build backend could not find the `aftermath` package.

### Background

Aftermath Studio began as a multi-agent scenario simulator for strategic foresight. That prototype lives in a separate archived repository. This repository restarts the project around serialized fiction, reusing its engine design.
