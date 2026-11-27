"""The MCP server: Claude's tools, each a thin wrapper over ``Studio``.

Run it with ``python -m aftermath`` (stdio). The Claude desktop app starts it as a local
MCP server; see the README for the configuration.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from aftermath import __version__
from aftermath.canon import CanonError
from aftermath.harness import ProviderError, Settings, load_settings

from .studio import Studio, StudioError

REPO_ROOT = Path(__file__).resolve().parents[2]

INSTRUCTIONS = """\
Aftermath Studio: you and the author build a fictional world, simulate it with cheap
agents and turn what happens into a weekly series of short stories.

- Start every working session with open_session (without a universe it lists them; with
  one it loads the last session summary, the open disagreements and the state of the
  canon). End it with close_session: the summary is how the next session knows where
  you left off.
- When you and the author disagree on something that matters, record both positions
  with record_disagreement instead of giving in or insisting.
- Universe documents are Markdown with YAML front matter: bible/ (core.md goes in front
  of every agent call, keep it short; history.md, places/, voice.md), characters/, arcs/,
  episodes/. Create characters with create_character so they enter the canon; give each
  a public line (what everybody knows) and keep secrets in the profile.
- Days are integers; day 0 is the start of the universe.
- run_trial and run_arc return a task id at once: poll task_status every minute or so,
  then read each round with round_summary. A trial never touches the canon.
- The repository and agent prompts are in English; stories are written in the
  universe's story_language. Talk with the author in their language.
"""

Language = Literal["es", "en", "ca", "fr", "it", "pt"]


def _errors[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Turn expected failures into tool errors with a message Claude can act on."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except (StudioError, CanonError, ProviderError, ValueError) as ex:
            raise ToolError(str(ex)) from ex

    return wrapper


def build_server(studio: Studio) -> MCPServer:
    server = MCPServer(
        "aftermath-studio",
        title="Aftermath Studio",
        instructions=INSTRUCTIONS,
        version=__version__,
    )

    # Every tool is async so it runs on the event loop's thread: the canon's SQLite
    # connections belong to that thread, and background simulations run on that loop.
    # (MCPServer runs plain functions in a worker thread.)
    def tool(fn: Callable[..., Awaitable[str]]) -> None:
        server.add_tool(_errors(fn), name=fn.__name__, description=fn.__doc__)

    # ---------------------------------------------------------------- session

    async def open_session(universe: str = "") -> str:
        """Start a working session. Without a universe: list the universes and examples.
        With one: its state, the last session's summary (decisions and pending items),
        open disagreements, cast, relationships, open threads and arcs. Call it first."""
        return studio.open_session(universe or None)

    async def close_session(
        universe: str, summary: str, decisions: list[str], pending: list[str]
    ) -> str:
        """End the session: save its summary in sessions/ and commit the universe. Write
        it for the next session, which starts without memory of this one: what was done,
        decisions taken (with the reason when it matters) and what is pending, in order."""
        return studio.close_session(universe, summary, decisions, pending)

    async def record_disagreement(
        universe: str,
        topic: str = "",
        author_position: str = "",
        claude_position: str = "",
        resolution: str = "",
        resolved_how: Literal["agreement", "ab_versions", "editorial_council", "author_decision"]
        | None = None,
        id: int | None = None,
    ) -> str:
        """Record a disagreement between the author and Claude, with both positions and
        their arguments, so Claude's judgement is not lost between sessions. To resolve an
        open one later, pass its id with resolution and resolved_how."""
        return studio.record_disagreement(
            universe, topic, author_position, claude_position, resolution, resolved_how, id
        )

    # --------------------------------------------------------------- universe

    async def create_universe(
        id: str, name: str, story_language: Language, example: str = ""
    ) -> str:
        """Create a universe folder in phase 1: bible stubs, empty cast and canon, git
        history. id: lowercase letters, digits and hyphens. story_language: the language
        its stories are written in. example: copy an example universe instead of starting
        empty (open_session without a universe lists them)."""
        return studio.create_universe(id, name, story_language, example or None)

    async def read_document(universe: str, path: str = "") -> str:
        """Read a document (e.g. bible/core.md, characters/marta.md) with its front matter.
        A folder path (bible, characters, arcs/a1) or nothing lists the documents."""
        return studio.read_document(universe, path)

    async def write_document(
        universe: str, path: str, body: str, meta: dict[str, Any] | None = None
    ) -> str:
        """Create or replace a Markdown document under bible/, characters/, visual-kit/,
        arcs/ or episodes/. body is the whole prose. meta is the whole front matter; leave
        it out to keep the current one. Show the author substantial changes first. Use
        create_character for new characters, so they enter the canon."""
        return studio.write_document(universe, path, body, meta)

    async def create_character(
        universe: str,
        id: str,
        name: str,
        public: str,
        profile: str,
        arrival_day: int = 0,
        status: Literal["active", "background", "retired"] = "active",
    ) -> str:
        """Add a character to the cast and the canon, with characters/<id>.md. public: one
        or two sentences everybody in the world knows (occupation, where they live, who
        they are to the town); the referee and the other characters see only that.
        profile: the private prose (age, desire, fear, secret, voice). A character knows
        nothing before arrival_day unless you relate them or the canon says so."""
        return studio.create_character(universe, id, name, public, profile, arrival_day, status)

    async def relate(
        universe: str,
        a: str,
        b: str,
        type: str = "",
        day: int = 0,
        tension: str = "",
        past: str = "",
        end: bool = False,
    ) -> str:
        """Set how two characters relate from a day on: type (siblings, ex-partners,
        creditor...), the past between them and the current tension, which is where the
        stories are. A later call keeps the history. end=true ends it on that day."""
        return studio.relate(universe, a, b, type, day, tension, past, end)

    # ------------------------------------------------------------- simulation

    async def run_trial(
        universe: str,
        rounds: int = 1,
        days_per_round: int = 7,
        start_day: int | None = None,
        characters: list[str] | None = None,
        max_cost_usd: float | None = None,
    ) -> str:
        """Run one or two throwaway rounds to see whether the world's rules and cast
        produce stories or break. Nothing enters the canon; reports go to arcs/_trials/.
        Returns a task id at once. Defaults: every active character, starting the day
        after the canon ends, the server's cost cap."""
        return studio.run_trial(
            universe, rounds, days_per_round, start_day, characters, max_cost_usd
        )

    async def run_arc(
        universe: str,
        arc_id: str = "",
        rounds: int = 4,
        days_per_round: int = 7,
        start_day: int | None = None,
        characters: list[str] | None = None,
        max_cost_usd: float | None = None,
    ) -> str:
        """Simulate an arc into the canon: consecutive rounds in which every active
        character acts and the referee decides what happened and who knows it. Returns a
        task id at once. A failed round stops the arc and keeps the rounds already done.
        arc_id defaults to a1, a2... Agree on the cost cap with the author."""
        return studio.run_arc(
            universe, arc_id or None, rounds, days_per_round, start_day, characters, max_cost_usd
        )

    async def run_session(
        universe: str,
        character: str,
        day: int | None = None,
        focus: str = "",
        trial: bool = True,
        max_cost_usd: float | None = None,
    ) -> str:
        """Run a private session between a character and the universe's session listener
        (sessions in universe.yaml): two agents talking in turns, with the opening and
        closing ritual, then the referee records what changed, known only by the two.
        focus: what is on the character's mind today (optional). trial=true (the default)
        writes nothing to the canon. Returns a task id; the transcript goes to
        episodes/sessions/ or episodes/_trials/sessions/."""
        return studio.run_session(universe, character, day, focus, trial, max_cost_usd)

    async def task_status(task_id: str = "") -> str:
        """State of a simulation task: rounds done, the round running now, what it has
        spent, and at the end the summary of each round. Without an id, lists the tasks."""
        return studio.task_status(task_id)

    async def round_summary(universe: str, round: str = "") -> str:
        """The report of a finished round (e.g. a1-r2, trial-1-r1): what each character
        did and privately thought, what entered the canon and who knows it, conflicts,
        discards and threads. Without a round, lists the arcs, trials and rounds."""
        return studio.round_summary(universe, round)

    for fn in (
        open_session,
        close_session,
        record_disagreement,
        create_universe,
        read_document,
        write_document,
        create_character,
        relate,
        run_trial,
        run_arc,
        run_session,
        task_status,
        round_summary,
    ):
        tool(fn)
    return server


def find_env() -> Path | None:
    """The ``.env`` to read: ``AFTERMATH_ENV``, else the working folder's, else the one
    next to the code. The desktop app may start the server from any folder."""
    for candidate in (os.environ.get("AFTERMATH_ENV"), ".env", REPO_ROOT / ".env"):
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    return None


def server_settings() -> Settings:
    env = find_env()
    settings = load_settings(env)
    universes = settings.universes_dir
    if not universes.is_absolute():
        # A relative folder is relative to the .env that names it (or to the code).
        base = env.parent if env else REPO_ROOT
        universes = (base / universes).resolve()
    return Settings(**{**settings.__dict__, "universes_dir": universes})


def main() -> int:
    studio = Studio(server_settings())
    try:
        build_server(studio).run("stdio")
    finally:
        studio.close()
    return 0
