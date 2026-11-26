# Aftermath Studio

**Build a fictional world with Claude, let it run, and turn what happens into a weekly series of short stories.**

Aftermath Studio is a local tool for writing serialized fiction together with an AI. You and Claude design a universe in conversation: its rules, its places, its cast and how they relate. Then a group of cheap AI agents plays the characters forward in time, week by week, and a referee keeps the canon consistent. Each week you and Claude pick one character and one event from that canon, and Claude writes a three-minute episode about it. The episode is voiced with ElevenLabs and illustrated with programmatic graphics.

The result is something like *Welcome to Night Vale*: one place, a recurring cast, episodes that stand alone but reward people who follow along. The tool's job is the hard part of that format, which is continuity: characters who remember what happened to them, and who only know what they have seen or been told.

> **Status:** early development. The design is settled (see [`docs/`](docs/)); the code is being written. Nothing here is usable yet.

## How it works

The work happens in two phases.

**Phase 1: design the universe.** You bring ideas, images and feelings; Claude gives them shape, proposes its own ideas and pushes back when something would weaken the world. A short trial simulation tests whether the rules produce stories. A test episode, never published, checks that the world works. When both of you approve, the universe is frozen as **Universe v1.0**: core rules, cast, relationships, narrative format, voices and visual kit.

**Phase 2: make episodes.** The world is simulated in arcs of about four in-world weeks. Every episode comes out of that canon, is checked for continuity, read cold by a model that has not seen your conversation, approved by you, and written back into the canon so the other characters inherit it.

Claude operates everything through MCP. You talk to Claude and read in a local web page that shows the bible, the cast, the arcs and the episodes, typeset for reading.

## Architecture in one paragraph

A single local Python process acts as an MCP server for Claude, runs the simulation engine and serves the reading room. Agents run on any OpenAI-compatible API (DeepSeek by default, chosen for cost and its context cache). Each universe is a folder: prose lives in Markdown files, structured canon (facts, who knows what and since when, relationships, events, costs) lives in SQLite. Your API keys stay on your machine. Full details in [`docs/architecture.md`](docs/architecture.md).

## Requirements

- Python 3.12 or later
- The Claude desktop app, to connect the MCP server
- A DeepSeek API key (or any OpenAI-compatible provider)
- An ElevenLabs account for voices (a paid plan if you publish commercially)

## Getting started

There is no MCP server yet. What works today is the canon store, the agent harness and the simulation engine, and you can check that your provider key works with the example universe:

```bash
python -m venv .venv
. .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -e .
cp .env.example .env          # then put your key in AGENTS_API_KEY
python -m aftermath.harness.smoke
```

To run a whole round, with every character and the referee writing to the canon (about one US cent; add `--language es` to get it in Spanish, `--keep` to keep the universe and read its reports):

```bash
python -m aftermath.engine.smoke --rounds 1
```

The first smoke test plays three short character turns in the [example universe](examples/salt-harbour/) and prints what each character does, how many tokens came from the provider's cache, the estimated cost (normally well under one US cent) and your balance before and after.

To follow the design, start with:

- [`docs/prd.md`](docs/prd.md): what the tool does, as user stories
- [`docs/architecture.md`](docs/architecture.md): how it is built

## Your universes are yours

The `universes/` folder is ignored by git on purpose. The worlds, characters and episodes you create are your work, not part of this project. Keep each universe in its own private repository if you want version control. A small fictional example universe will live in [`examples/`](examples/).

## Authorship

Aftermath Studio is designed and built by Fran Barbero together with Claude (Anthropic). Series made with it are meant to credit both, in the same spirit.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Please read the [code of conduct](CODE_OF_CONDUCT.md) and the [security policy](SECURITY.md) first.

## License

[GNU Affero General Public License v3.0](LICENSE). You can use, study, modify and share it. If you run a modified version as a network service, you must offer its source code to its users.
