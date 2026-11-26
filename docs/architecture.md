# Architecture: literary mode

Version 1.0 · 26 November 2026 · Fran Barbero and Claude

This document turns the [product requirements](prd.md) into architecture. References like US-NN point to its user stories.

## Summary

Aftermath Studio is one local process on the author's machine that does three things: it is an MCP server for Claude, an engine that runs agents against an OpenAI-compatible API, and a local web page for reading. Claude talks with the author and operates everything over MCP; the agents only see what the engine gives them; the author reads in the browser.

Core decisions:

- **A universe is a folder.** It holds its documents in Markdown and its canon database. It can be copied, versioned with git and opened without the tool.
- **Two sources of truth, each for its own kind of data.** Prose (bible, profiles, episodes) lives in Markdown files; structured data (facts, who knows what, relationships, events, costs) lives in SQLite.
- **One Python process.** The earlier prototype engine was Python and ran against DeepSeek; its output validation and event log carry over.
- **Keys stay on the author's machine.** Provider keys are read from environment variables or a local `.env`; neither Claude nor the interface ever sees them.

## Overview

```
 Author ──talks──▶ Claude ──MCP──▶ ┌──────────── local process ────────────┐
   │                 │             │  MCP server (35 tools)                │
   │                 │             │        │                              │
   │                 │             │  Engine + agent harness ──────────────┼──▶ DeepSeek API (agents)
   │                 │             │        │                    └─────────┼──▶ ElevenLabs API (episode audio)
   │                 │             │  Universe canon (Markdown + canon.db) │
   │                 │             │        │                              │
   └──reads─────────────────────────▶ Local web (reading room)            │
                     │             └───────────────────────────────────────┘
                     └──designs voices──▶ ElevenLabs hosted MCP connector
```

Everything goes through one local process; only calls to the model provider and ElevenLabs leave the machine. The web page also tells the server what the author is looking at, so Claude knows.

## Source of truth and folders

Each universe lives in its own folder under `universes/`, which is outside this repository's version control. What a person would read is Markdown; what is queried or cross-referenced lives in `canon.db`.

```
universes/
  <universe>/
    universe.yaml     name, phase (1 or 2), bible version, story language, settings
    bible/
      core.md         the core (≤ ~3,000 words), fixed prefix of every agent call
      places/         one .md per place, fetched by tool
      history.md      long background
      voice.md        voice guide and narrative format
      amendments.md   changes to the core after v1.0
    characters/       one .md per character: profile, voice (voice_id) and visual kit
    visual-kit/       palette, typography and reusable components
    arcs/<arc>/       summary of every round and simulation material
    episodes/<NNN>/   text versions, voice script, audio, visual script and video
    sessions/         summary of every working session (US-42)
    canon.db          SQLite: facts, knowledge, relationships, events, costs
    canon.jsonl       readable dump of canon.db, for diffs in git
```

Rules:

- **Markdown with YAML front matter.** Every profile and episode carries its structured data on top (id, status, version) and prose below. Claude and the author can read them without the tool.
- **The database can be rebuilt.** `canon.jsonl` is written after every committed change; if `canon.db` is damaged or missing, it is regenerated from the dump. Only the dump is versioned: the universe's `.gitignore` excludes `canon.db`.
- **Git per universe.** Every approval (episode, amendment, v1.0 close) makes a commit. The version history of US-17 comes from there.
- **No keys inside `universes/`.** A universe can be shared without risk.

## Canon data model

The centre of the model is the **fact with an in-world date** and the **knowledge** table, which says which character knows which fact and since when. Together they answer "what does Marta know on day 40?", the question the simulation, the writing and the continuity check all depend on.

| Table | Key fields | Purpose |
| --- | --- | --- |
| `characters` | id, name, status (active, background, retired), arrival date, profile file | Who exists and in what state |
| `relationships` | character A, character B, type, tension, from, to | The relationship graph; a change closes one row and opens another |
| `facts` | id, text, in-world date, origin (simulation, episode, author, amendment), source arc or episode, status | What is true in the universe |
| `knowledge` | character, fact, since (in-world date), how (lived it, was told, read it…) | Who knows what and since when |
| `threads` | id, description, opened in, closed in, status | Open mysteries and promises (US-21) |
| `arcs`, `rounds` | id, in-world dates, active characters, status | Simulation by arcs of about four weeks |
| `episodes` | id, character, facts it draws on, status, planned week, current version | The schedule (US-26) and the link to the canon |
| `disagreements` | topic, author's position, Claude's position, resolution, date | The record of US-35 |
| `events` | time, type, actor, data, tokens, cost | Everything that happens; used to audit, resume and compute costs |

**In-world time is an integer day.** Day 0 is the universe's starting point. Each universe can have its own calendar (declared in `universe.yaml`), and the interface converts days into it for display; the canon itself never depends on a real-world calendar.

**Knowledge rules.** Nobody can know a fact before the day it happens. When a character learns the same fact twice, the earliest date wins. Relationships are stored per unordered pair, with one open row at a time; a change on the same day replaces the open row instead of stacking a zero-length one.

The key query, in words: give me the facts dated on or before *D* that character *C* has known since a date on or before *D*, excluding facts voided by an amendment. It underpins the `what_i_know` tool and the continuity check (US-19).

When an episode is approved (US-20), Claude extracts its new facts, the author reviews them, and they are written to `facts` and `knowledge` in one transaction together with the approval event.

## MCP tools for Claude

The server exposes 35 tools in six families. Long operations (a round, an audio render) return a task id immediately and are polled later, so the conversation is never blocked.

| Family | Tools | Phase | Stories |
| --- | --- | --- | --- |
| Session | `open_session` (loads the last summary and open disagreements), `close_session`, `record_disagreement` | Both | US-35, US-42 |
| Universe | `create_universe`, `read_document`, `write_document`, `lock_rule`, `propose_amendment`, `create_character`, `relate`, `retire_character`, `close_v1` | Phase 1 and amendments | US-01–08, US-37, US-38 |
| Simulation | `run_trial`, `run_arc`, `inject_event`, `task_status`, `round_summary` | Both | US-09–13, US-36 |
| Canon | `what_knows`, `query_canon`, `open_threads`, `check_continuity`, `approve_episode` | Phase 2 | US-19–22 |
| Episodes and production | `candidates`, `interview`, `save_version`, `cold_read`, `voice_script`, `render_audio`, `visual_script`, `cost` | Phase 2 | US-14–18, US-24, US-29, US-44–46 |
| Shared desk | `get_user_context`, `point_to`, `annotate`, `begin_intervention`, `end_intervention` | Both | US-39–41 |

**How `candidates` ranks (US-14).** "Dramatic strength" is measured mostly from the canon's knowledge table: the strongest material is an asymmetry, a fact one character knows about another that the other does not know they know, or two characters misreading the same fact. The `knowledge` table finds those pairs directly; the characters' private lines in the round reports say how each one reads them. Found in the first real run: Ion says "I never forgot" on the pier meaning the debt, Marta hears it as her old secret, and the shell with her voice is in Ion's jar without her knowing. Candidates are ranked by that kind of gap first, then by how long the character has been off screen.

**How the server runs.** One `Studio` object per server process holds the open universes and the background tasks; `aftermath/server/app.py` only maps each tool to a `Studio` method and turns expected failures into tool errors with a readable message. Every tool is async, so it runs on the event loop's thread: the canon's SQLite connections belong to that thread, and so do the simulations. A simulation is an asyncio task in the server process, one at a time per universe; while it runs, the bible, the profiles and the relationships cannot change, so an arc never mixes two versions of the world. Tasks do not survive a restart, but every finished round is already in the canon. A session summary is a Markdown file in `sessions/`, and `close_session` commits the universe.

**Implemented so far:** `open_session`, `close_session`, `record_disagreement` (which also resolves an open disagreement by id), `create_universe` (empty, or copied from an example), `read_document` (a folder path lists documents), `write_document` (keeps the front matter unless given a new one), `create_character` (requires the `public` line), `relate` (with `end` to close a relationship), `run_trial` (one or two rounds, reports under `arcs/_trials/trial-N/`), `run_arc`, `task_status` and `round_summary`.

Two things are deliberately not tools, because Claude does them directly: writing the episode prose (Claude writes it and stores it with `save_version`), and designing voices (Claude uses the ElevenLabs MCP connector and stores the `voice_id` in the profile with `write_document`).

## Agent harness

The harness is a short, purpose-built loop over any OpenAI-compatible chat API. Characters, the referee, the continuity checker and the cold reader are the same component with different prompts and tools. Agent prompts are written in English; each universe declares the language its stories are written in.

**How each call is assembled**, in this order to make the most of the provider's context cache:

1. Fixed role instructions (character, referee, continuity or cold reader).
2. `bible/core.md`, identical in every call of the universe.
3. The character profile, identical in all of that character's calls during an arc.
4. Variable content last: in-world date, what the character knows up to that date, the round's events and the task.

The first three blocks form the prefix the provider caches. Changing a comma in the core invalidates the cache for the whole universe, so amendments are batched and never applied mid-arc.

**Agent tools:** `consult_bible` (places and background), `character_profile`, `relationships` and `what_i_know`. All of them return only what that agent can know at that date; the harness applies the filter, not the model. In a round, the task already carries what the character knows and their relationships, so characters only get `character_profile` and `consult_bible`, plus `what_i_know` when the task's list of facts had to be cut. In the first real runs they called the redundant tools anyway, a turn each for nothing.

**The loop:** call → if the model asks for tools, run them and return the results → repeat until a final answer, with at most 6 turns per agent.

**Public and private profiles.** A character profile's front matter carries a `public` line: what everybody in the world knows (occupation, where they live, who they are to the town). The referee sees every character's public line, and so does every agent for the others; the rest of the profile, with the secret and the inner life, only reaches that character's own agent. Without it, the referee in the first real run let Marta talk to "the woman who owns the harbour bar", which is Ion's.

**Validated outputs:** every role answers in a fixed format, validated with pydantic. If validation fails, one retry with the error shown; if it fails again, the round continues without that agent and the failure is logged.

**Caps (US-29):** maximum turns per agent, tokens per call and cost per operation. When any cap is hit, the harness stops, saves state and tells Claude.

**Cost:** every response includes cache-hit input tokens, cache-miss input tokens and output tokens (on DeepSeek, `prompt_cache_hit_tokens`, `prompt_cache_miss_tokens` and `completion_tokens`). The harness multiplies each by the model's rate for the current time band (peak or off-peak) and stores the result in `events`, together with a fingerprint of the prefix, so a cache that misses when it should hit is easy to spot. Rates live in `aftermath/harness/rates.yaml`, updated by hand (or another file named in `AFTERMATH_RATES`); the band is taken from the time the request starts. The account balance is read (`GET /user/balance` on DeepSeek) before and after every long operation to reconcile.

**Tool definitions are part of the prefix.** Every call of a role declares the same tools in the same order, including the last turn, where the model is told to answer (`tool_choice: none`) instead of having its tools removed.

**What agent tools reveal.** `what_i_know` and `relationships` answer from the canon for the agent's character and day. `character_profile` returns the agent's own full profile, but for anyone else only their name, status and what they are to the agent, because profiles hold secrets. A character who has not arrived yet does not exist for the others. `consult_bible` reads the history and places, not the voice guide.

**Concurrency:** the characters in a round run in parallel, with a configurable maximum of simultaneous calls. The referee waits for all of them.

## Simulation rounds

A round covers a few in-world days (a week by default); an arc chains rounds, four by default.

1. **Characters act.** Every active character who has arrived by the end of the round decides one to three actions: day, place, who is present, words said aloud and facts passed on to someone. They decide from what they know the day before the round starts; that knowledge, their relationships and the ids of the other characters go in the variable part of the call, so tools are only needed for the bible and profiles. They also write a private line, in the first person, that no one in the world reads: material for the episodes. Characters run in parallel with at most 4 turns each.
2. **The referee resolves.** It receives every action with an id (`marta/2`), the canon up to the start of the round with who knows each fact, and the open threads. It answers with new facts (each citing the actions it comes from and who knows it since when), existing facts someone learns, conflicts decided with a reason, discarded actions with a reason, and new open threads. Its rules come from the prototype: every action is either used or discarded; merge duplicates citing all ids; a character's plans about someone else are not facts about that person; invented details enter only if they close no options; a cap on facts per round (`settings.max_facts_per_round`, 8 by default).
3. **The harness checks it.** Days inside the round, ids that exist, nobody knowing something before it happens, every action accounted for. Problems go back to the referee once, like a malformed answer.
4. **One transaction writes it.** Facts, knowledge, threads and the round row enter the canon together, or nothing does. A readable report (`arcs/<arc>/<round>.md`, with each character's private line) and the raw material (`.json`) are written next to it.

Threads are closed as well as opened: the referee sees the open ones with their ids and closes those a round answers, saying how. It opens at most three new ones per round (`settings.max_threads_per_round`). An action is either used in a fact or discarded because it did not happen, never both.

If a round fails (more than half the characters, the referee twice, or the cost cap), the arc stops there: the rounds already done stay in the canon. Each arc is committed to the universe's git.

**Trials (US-36)** run the same arcs on a throwaway copy of `canon.db`. Their reports go to `arcs/_trials/<arc>/` so they can be read, their costs are logged in the real canon, and nothing else reaches it.

## Voices and video

Voices are designed in conversation and produced through the API; video is generated by Claude with programmatic graphics from the universe's visual kit.

**Voice design (phase 1).** Claude writes each voice description from the profile and uses the ElevenLabs hosted MCP connector to generate samples. Author and Claude listen and choose; the `voice_id` and a sample are stored in the character profile, or in `bible/voice.md` for the narrator.

**Episode audio (phase 2)**, inside the engine with the ElevenLabs API:

1. `voice_script` turns the approved text into a list of turns: speaker, text and delivery directions in square brackets, according to the universe's narrative format.
2. `render_audio` splits it into chunks under 2,000 characters, renders them with Text to Dialogue (Eleven v4) and the voices from the profiles, with a fixed seed for reproducibility.
3. The chunks are stitched into one file under `episodes/<NNN>/audio/`, together with the duration of every turn, which the video uses.
4. Regenerating a chunk (US-45) repeats only that chunk and re-stitches the file.

**Video (phase 2).** `visual_script` produces a list of shots: duration (taken from the audio), what is seen, which visual-kit components are used and which line it accompanies. Claude renders the video from those pieces and the final audio in its own workspace, and the result is saved to `episodes/<NNN>/video/` through the connected folder. If the file bridge falls short, rendering moves into the engine.

## Local web interface

The interface is a reading room served by the same process on `http://localhost`, with five views and no editing forms in v1.

| View | What it shows |
| --- | --- |
| Bible | The core, places, voice and amendments, typeset and linked |
| Cast | Relationship graph; selecting a character opens their living profile with voice, episodes and what they know |
| Arcs | Readable summary of every round: what each character did and what the referee accepted or rejected |
| Episodes | The schedule with statuses; each episode with its text, comparable versions, audio and video |
| Session | Decisions and disagreements of the current session, Claude's activity and running cost |

**Sharing context with Claude.** The browser reports the current view, document and selected text to the server; `get_user_context` reads it from there. In the other direction, `point_to` and `annotate` tell the browser what to open and highlight, over a Server-Sent Events channel. `begin_intervention` shows a "Claude is editing" notice on the document.

**Comfortable reading.** Markdown is rendered to HTML with book typography and no visible symbols. Mentions of characters and places link to their profiles automatically.

## Stack

| Piece | Choice | Why |
| --- | --- | --- |
| Language | Python 3.12+ | Proven in the prototype; runs natively on Windows |
| MCP server | Official MCP Python SDK | Same pattern as Four Hands Studio |
| Web | FastAPI with Server-Sent Events | Light, async, same process |
| Data | SQLite (standard library) and Markdown with YAML front matter | No separate servers; readable without the tool |
| API calls | async httpx | Model provider and ElevenLabs in parallel without threads |
| Validation | pydantic | Every role's output format defined in one place |
| Versions | git per universe | History and comparison without inventing anything |

## Decisions

- **Startup:** the Claude desktop app launches the tool as a local MCP server, and the web interface lives inside the same process; the reading room is available while the app is open. A standalone service can come later.
- **Video rendering:** in Claude's workspace, as in earlier story projects; it moves into the engine only if the file bridge falls short.
- **Models:** the cheap tier for characters. For the referee and continuity checker, the cheap and premium tiers are compared in the first tests and the better value wins.

## Risks

- **The provider's cache is best effort.** If it misses often, input cost rises sharply. It is visible in the event log from the first round.
- **Character quality on the agent model.** The prototype's runs went well, but its agents were experts, not fictional characters. The phase 1 test episode checks this.
- **ElevenLabs delivery directions.** Their documentation says the feature is still in active development. Test how they sound in the story language before relying on them.
- **Fact extraction when approving an episode.** A missed fact leaves the canon incomplete without anyone noticing. That is why the author reviews them before saving.
- **Long sessions with Claude.** The conversation context fills up. The session summary (US-42) allows starting a new one without losing the thread.
