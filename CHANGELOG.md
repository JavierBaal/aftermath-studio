# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/).

## [Unreleased]

### Added

- Project scaffold: licence, contribution guide, code of conduct, security policy.
- Product requirements (`docs/prd.md`) and architecture (`docs/architecture.md`) for the literary mode.
- Package layout for the MCP server, engine, agent harness, canon store, voices, video and web interface.
- Canon store (`aftermath.canon`): SQLite schema for characters, relationships, facts, knowledge, threads, arcs, rounds, episodes, disagreements and events; the `what_knows` and `who_knows` queries; a `canon.jsonl` dump written after every change, from which `canon.db` can be rebuilt; universe folders with Markdown documents and YAML front matter; and git history per universe.

- Agent harness (`aftermath.harness`): async client for OpenAI-compatible APIs with retries and DeepSeek's balance endpoint; cost per call from a hand-maintained rates file with peak and off-peak bands; prompt prefix assembled for the provider's cache; agent tools (`what_i_know`, `relationships`, `character_profile`, `consult_bible`) filtered by the canon; the agent loop with tool calls, pydantic-validated answers, one retry that shows the error, a turn cap and a spending cap; parallel rounds with a second chance for failed agents and an abort when more than half fail.
- Example universe, Salt Harbour, as a seed (`examples/salt-harbour/`), and `python -m aftermath.harness.smoke` to check a provider key and the cache with three real character turns.

### Fixed

- `pip install -e .` failed because the build backend could not find the `aftermath` package.

### Background

Aftermath Studio began as a multi-agent scenario simulator for strategic foresight. That prototype lives in a separate archived repository. This repository restarts the project around serialized fiction, reusing its engine design.
