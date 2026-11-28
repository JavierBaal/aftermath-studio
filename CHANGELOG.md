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

- Simulation engine (`aftermath.engine`): character turns (actions with day, place, people present, words said aloud and facts passed on, plus a private line) and the referee's resolution (new facts with sources and witnesses, learning, conflicts, discards, open threads), both validated against the canon; `run_round` writes the result in one transaction with a readable report; `run_arc` chains rounds and commits the universe; trials run on a scratch copy of the canon.
- `python -m aftermath.engine.smoke` runs a real arc on the example universe.
- Agent loop: identical repeated tool calls are answered with a pointer instead of being run again; a `validate` hook sends semantic problems back to the model once.

- Character profiles carry a `public` line in their front matter, shown to the referee and to the other characters; the secret stays private.
- The referee closes open threads (with how they ended) and opens at most three per round; an action can no longer be both used and discarded; fact texts no longer repeat their day.

- MCP server (`aftermath.server`, started with `python -m aftermath`): the first twelve tools for Claude. Session: `open_session`, `close_session` (summary in `sessions/`, committed) and `record_disagreement`. Universe: `create_universe`, `read_document`, `write_document`, `create_character` and `relate`. Simulation: `run_trial` and `run_arc` as background tasks, `task_status` and `round_summary`. The bible, profiles and relationships are frozen while a simulation runs. The server finds its `.env` through `AFTERMATH_ENV`, the working folder or the repository, and reads a relative universes folder next to that `.env`.
- `run_arc` reports progress before and after each round.
- Hidden documents and special agents (`aftermath.engine.agents`). Bible documents with `audience: arbiter_only` reach the referee's prompt and never a character's, not even through `consult_bible`. A universe can declare `special_agents` in `universe.yaml`: cast members that play from their own role document, may know everything the rest of the cast knows a few days late (`knows: everyone`, `lag_days`), may act in secret (`hidden`, so the referee keeps the authorship out of the other characters' knowledge), receive the authors' `directive` with every task and may run on their own `model`. Their role says plainly that the work is fiction, so the model plays the part as an actor does.
- Sessions (`aftermath.engine.sessions`, MCP tool `run_session`): a private conversation between a character and the special agent named in `sessions.listener`, two agents speaking in turns with the universe's opening and closing ritual, until the character closes or `max_exchanges` runs out. The referee, who reads what both thought and did not say, records what changed as facts known only by the two, so what the listener asked weighs on the character's next round. Transcripts go to `episodes/sessions/` (`episodes/_trials/sessions/` in a trial, which writes nothing to the canon). A session records few facts: `sessions.max_facts` (3) and `sessions.max_threads` (1).
- The referee gets 32k output tokens and two chances to fix a rejected answer (`Caps.max_retries`).

### Changed

- In a round, characters no longer get the `relationships` tool, nor `what_i_know` unless their task's list of facts was cut: both are already in the task, and agents called them anyway.
- The MCP SDK is pinned to version 2 (`mcp>=2.3,<3`).

- Special agents can have a `systems` document (what they perceive and control beyond what people tell them) and take their `turn` at the end of the round (`turn: end`, at most `max_interventions` a night): they see what their systems registered and what each person said in the daily sessions, act through their systems, and a night referee turns that into canon dated on the last day.
- Daily sessions (`sessions.daily: true`): every character writes one line a day about their routine session with the listener, without spending an action on it; those notes reach the listener that night, the character in the next round, and both in later sessions. A played session replaces that day's note.
- The referee logs what the systems registered (`system_log`, outside the canon) and proposes the sessions worth playing (`session_candidates`, `sessions.candidates`); reports and `run_trial` list them.
- `pacing` in `universe.yaml`: the authors' pace for every referee, so the hidden truth does not surface faster than the season allows.

- A night intervention can be set up for the coming days with `when`, a moment or a condition its systems would detect; the next round's referee plays it if that comes about, and then it is spent.

### Fixed

- Characters no longer decide what they find: their actions say what they look for, and the referee decides what is there from the hidden truth and the pace. A fact is one event; the listener no longer makes up past records, and a session's referee does not take such claims as facts.
- Nothing physical happens that nobody did: a sound or a light that no action and no secret set-up causes enters as a character's perception, and no system registers it.
- A referee who leaves one or two actions out no longer stops the round after its retries: those actions are discarded, and the report says the referee left them out.
- The pace no longer makes the referee discard everyday life, romance or the cast's conflicts: it limits only what brings the hidden truth closer.
- People outside the cast no longer get invented names, and a character can no longer decide what another said or did out of their sight: what they overhear enters as their perception.
- A visitor who says the closing ritual in their last line no longer says it twice.
- `pip install -e .` failed because the build backend could not find the `aftermath` package.
- The example universe had Ion as Marta's younger brother but older than her.

### Background

Aftermath Studio began as a multi-agent scenario simulator for strategic foresight. That prototype lives in a separate archived repository. This repository restarts the project around serialized fiction, reusing its engine design.
