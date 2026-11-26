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

Install it and put your provider key in `.env`:

```bash
python -m venv .venv
. .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -e .
cp .env.example .env          # then put your key in AGENTS_API_KEY
```

### Connect it to Claude

Add the server to the Claude desktop app's configuration (Settings → Developer → Edit config, the file `claude_desktop_config.json`) and restart the app. Use the full path of the virtual environment's Python and of your `.env`:

```json
{
  "mcpServers": {
    "aftermath-studio": {
      "command": "/path/to/aftermath-studio/.venv/bin/python",
      "args": ["-m", "aftermath"],
      "env": { "AFTERMATH_ENV": "/path/to/aftermath-studio/.env" }
    }
  }
}
```

On Windows the command is `C:\\path\\to\\aftermath-studio\\.venv\\Scripts\\python.exe`, with the backslashes doubled. A relative `AFTERMATH_UNIVERSES_DIR` in the `.env` (`./universes` by default) is read next to that `.env`, wherever the app starts the server from.

Then ask Claude to open a session. These tools are ready:

| Family | Tools |
| --- | --- |
| Session | `open_session`, `close_session`, `record_disagreement` |
| Universe | `create_universe`, `read_document`, `write_document`, `create_character`, `relate` |
| Simulation | `run_trial`, `run_arc`, `task_status`, `round_summary` |

Simulations run in the background: `run_trial` and `run_arc` return a task id at once and Claude polls `task_status`. A one-week round with two characters costs under one US cent on DeepSeek.

### Without Claude

Two smoke tests check your provider key and the engine on the [example universe](examples/salt-harbour/). The first plays three short character turns and prints the cache hits, the estimated cost and your balance before and after; the second runs whole rounds with the referee (add `--language es` to get them in Spanish, `--keep` to keep the universe and read its reports):

```bash
python -m aftermath.harness.smoke
python -m aftermath.engine.smoke --rounds 1
```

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
