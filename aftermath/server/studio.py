"""What the MCP tools do, without MCP: one ``Studio`` per server process.

Every method takes plain values and returns Markdown text for Claude to read, or raises
``StudioError`` with a message Claude can act on. ``app.py`` only maps these methods to
MCP tools, so everything here can be tested directly.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, get_args

import httpx

from aftermath.canon import CanonError, Document, Universe, create_universe, open_universe
from aftermath.canon.seed import seed_universe
from aftermath.canon.store import CharacterStatus, Resolution
from aftermath.canon.universe import CORE, CORE_WORD_LIMIT
from aftermath.engine import Engine, RoundSpec, run_arc, run_session
from aftermath.engine.report import arc_folder
from aftermath.engine.sessions import session_config
from aftermath.harness import ChatClient, CostMeter, Settings, load_rates

from .tasks import Task, TaskRegistry, TaskState

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_ROUND = re.compile(r"^(?P<arc>.+)-r\d+$")
# Documents that agents read: changing them while a simulation runs would mix two
# versions of the world in one arc (and break the provider's cache halfway).
_FROZEN_WHILE_RUNNING = ("bible/", "characters/")


class StudioError(Exception):
    """Something Claude asked for that cannot be done, with the reason."""


def _bullets(items: list[str], empty: str = "None.") -> list[str]:
    return [f"- {i}" for i in items] if items else [empty]


class Studio:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self.tasks = TaskRegistry()
        self._universes: dict[str, Universe] = {}
        self._sessions: dict[str, tuple[int, str]] = {}  # universe -> (event id, opened at)
        self._transport = transport
        self._sleep = sleep
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def universes_dir(self) -> Path:
        return self.settings.universes_dir

    # ---------------------------------------------------------------- universes

    def universe(self, uid: str) -> Universe:
        if uid in self._universes:
            return self._universes[uid]
        if not _ID.match(uid or ""):
            raise StudioError(f"{uid!r} is not a universe id")
        root = self.universes_dir / uid
        try:
            u = open_universe(root)
        except CanonError as ex:
            raise StudioError(f"no universe {uid!r} in {self.universes_dir}") from ex
        self._universes[uid] = u
        return u

    def universe_ids(self) -> list[str]:
        if not self.universes_dir.is_dir():
            return []
        return sorted(
            p.name for p in self.universes_dir.iterdir() if (p / "universe.yaml").is_file()
        )

    def close(self) -> None:
        for u in self._universes.values():
            u.close()
        self._universes.clear()

    def _not_running(self, uid: str, what: str) -> None:
        busy = self.tasks.running(uid)
        if busy:
            raise StudioError(
                f"cannot {what} while {busy.id} is simulating {uid} ({busy.description}); "
                "wait for it with task_status"
            )

    # ------------------------------------------------------------------ session

    def open_session(self, universe: str | None = None) -> str:
        if not universe:
            return self._studio_overview()
        u = self.universe(universe)
        event = u.canon.log_event("session_open", "claude")
        self._sessions[universe] = (event, self._clock().isoformat(timespec="minutes"))
        return self._universe_overview(u)

    def close_session(
        self, universe: str, summary: str, decisions: list[str], pending: list[str]
    ) -> str:
        u = self.universe(universe)
        if not summary.strip():
            raise StudioError("the session summary is empty")
        since, opened = self._sessions.pop(universe, (0, ""))
        now = self._clock()
        spent = u.canon.total_cost(since) if since else 0.0
        day = now.date().isoformat()
        n = 1 + sum(
            1 for p in u.list_documents("sessions") if PurePosixPath(p).stem.startswith(day)
        )
        path = f"sessions/{day}-{n:02d}.md"
        meta = {
            "date": day,
            "opened": opened or None,
            "closed": now.isoformat(timespec="minutes"),
            "simulation_cost_usd": round(spent, 6),
        }
        body = [f"# Session {day}" + (f" ({n})" if n > 1 else ""), "", summary.strip(), ""]
        body += ["## Decisions", "", *_bullets(decisions), ""]
        body += ["## Pending", "", *_bullets(pending), ""]
        u.write_document(path, Document(meta, "\n".join(body)))
        u.canon.log_event("session_close", "claude", {"summary": path})
        commit = u.commit(f"Session {day}" + (f" ({n})" if n > 1 else ""))
        out = f"Saved {path}."
        if commit:
            out += f" Committed as {commit}."
        open_d = u.canon.disagreements(open_only=True)
        if open_d:
            out += f" {len(open_d)} disagreement(s) still open."
        return out

    def record_disagreement(
        self,
        universe: str,
        topic: str = "",
        author_position: str = "",
        claude_position: str = "",
        resolution: str = "",
        resolved_how: str | None = None,
        id: int | None = None,
    ) -> str:
        u = self.universe(universe)
        if resolved_how is not None and resolved_how not in get_args(Resolution):
            raise StudioError(f"resolved_how must be one of {', '.join(get_args(Resolution))}")
        if id is not None:
            if not (resolution.strip() and resolved_how):
                raise StudioError("to resolve a disagreement, give its resolution and resolved_how")
            d = u.canon.resolve_disagreement(id, resolution.strip(), resolved_how)
            return f"Disagreement {d.id} ({d.topic}) resolved by {d.resolved_how}."
        if not (topic.strip() and author_position.strip() and claude_position.strip()):
            raise StudioError("a disagreement needs its topic and both positions")
        d = u.canon.record_disagreement(
            topic.strip(), author_position.strip(), claude_position.strip()
        )
        if resolution.strip() and resolved_how:
            d = u.canon.resolve_disagreement(d.id, resolution.strip(), resolved_how)
            return f"Disagreement {d.id} recorded and resolved by {d.resolved_how}."
        return f"Disagreement {d.id} recorded as open. Resolve it later with its id."

    def _studio_overview(self) -> str:
        ids = self.universe_ids()
        lines = ["# Aftermath Studio", "", f"Universes folder: {self.universes_dir}", ""]
        if not ids:
            lines.append("No universes yet. Create one with create_universe.")
        for uid in ids:
            u = self.universe(uid)
            last = u.list_documents("sessions")
            lines.append(
                f"- {uid}: {u.config.get('name')} · phase {u.config.get('phase')} · "
                f"{len(u.canon.characters())} characters · canon up to day {u.canon.last_day()}"
                + (f" · last session {PurePosixPath(last[-1]).stem}" if last else "")
            )
        examples = self._examples()
        if examples:
            lines += ["", "Examples that create_universe can copy: " + ", ".join(examples) + "."]
        lines += ["", "Open a universe with open_session(universe=<id>)."]
        if not self.settings.agents_api_key:
            lines += ["", "Warning: AGENTS_API_KEY is not set, so simulations cannot run."]
        return "\n".join(lines)

    def _universe_overview(self, u: Universe) -> str:
        c, cfg = u.canon, u.config
        lines = [
            f"# {cfg.get('name')} ({u.id})",
            "",
            (
                f"Phase {cfg.get('phase')} · bible {cfg.get('bible_version')} · stories in "
                f"{cfg.get('story_language')} · folder {u.root}"
            ),
        ]
        undecided = [k for k, v in (cfg.get("settings") or {}).items() if v is None]
        if undecided:
            lines.append("Not decided yet: " + ", ".join(undecided) + ".")
        try:
            words = u.core_words()
            lines.append(f"Core: {words} words (limit {CORE_WORD_LIMIT}).")
        except CanonError:
            lines.append("Core: missing.")

        last = u.list_documents("sessions")
        lines += ["", "## Last session", ""]
        if last:
            doc = u.read_document(last[-1])
            lines += [f"({last[-1]})", "", doc.body.strip()]
        else:
            lines.append("This is the first session.")

        lines += ["", "## Open disagreements", ""]
        lines += _bullets(
            [
                f"[{d.id}] {d.topic}. Author: {d.author_position} Claude: {d.claude_position}"
                for d in c.disagreements(open_only=True)
            ]
        )

        lines += ["", "## Cast", ""]
        cast = c.characters()
        rels = c.relationships()
        related = {x for r in rels for x in (r.a, r.b)}
        for ch in cast:
            public = u.public_description(ch.id)
            flags = []
            if not public:
                flags.append("no public line")
            if ch.id not in related and len(cast) > 1:
                flags.append("isolated")
            lines.append(
                f"- {ch.id}: {ch.name} · {ch.status} · arrives day {ch.arrival_day}"
                + (f". {public}" if public else "")
                + (f" ({', '.join(flags)})" if flags else "")
            )
        if not cast:
            lines.append("Nobody yet.")
        lines += ["", "## Relationships", ""]
        lines += _bullets(
            [
                f"{r.a} – {r.b}: {r.type}" + (f"; tension: {r.tension}" if r.tension else "")
                for r in rels
            ]
        )

        lines += ["", "## Canon", ""]
        facts = c.facts()
        lines.append(
            f"Up to day {c.last_day()} · {len(facts)} facts · spent ${c.total_cost():.4f}."
        )
        threads = c.threads(status="open")
        lines += ["", "Open threads:"]
        lines += _bullets([f"[{t.id}] {t.description} (day {t.opened_day})" for t in threads])
        arcs = c.arcs()
        lines += ["", "Arcs:"]
        lines += _bullets([f"{a.id}: days {a.start_day}–{a.end_day}, {a.status}" for a in arcs])
        trials = self._trial_ids(u)
        if trials:
            lines += ["", "Trials (outside the canon): " + ", ".join(trials) + "."]

        tasks = self.tasks.all(u.id)
        if tasks:
            lines += ["", "## Tasks in this server", ""]
            lines += [f"- {t.id}: {t.description}, {t.state}" for t in tasks]
        return "\n".join(lines)

    # ----------------------------------------------------------------- universe

    def _examples(self) -> list[str]:
        if not EXAMPLES_DIR.is_dir():
            return []
        return sorted(p.name for p in EXAMPLES_DIR.iterdir() if (p / "seed.yaml").is_file())

    def create_universe(
        self, id: str, name: str, story_language: str, example: str | None = None
    ) -> str:
        self.universes_dir.mkdir(parents=True, exist_ok=True)
        try:
            if example:
                if example not in self._examples():
                    raise StudioError(
                        f"no example {example!r}; available: {', '.join(self._examples()) or 'none'}"
                    )
                u = seed_universe(EXAMPLES_DIR / example, self.universes_dir, id)
                if name:
                    u.config["name"] = name
                if story_language:
                    u.config["story_language"] = story_language
                u.save_config()
                u.commit("Name and language of the copied example")
            else:
                u = create_universe(self.universes_dir, id, name, story_language)
        except CanonError as ex:
            raise StudioError(str(ex)) from ex
        self._universes[id] = u
        return (
            f"Created {name or u.config['name']} ({id}) in {u.root}"
            + (f", copied from the {example} example" if example else "")
            + ". It is in phase 1: next come the bible core (bible/core.md), the places, "
            "the voice guide and the cast. Open it with open_session."
        )

    def read_document(self, universe: str, path: str = "") -> str:
        u = self.universe(universe)
        path = path.strip().strip("/")
        try:
            if not path or not path.endswith(".md"):
                docs = u.list_documents(path)
                return "\n".join(docs) if docs else f"No documents in {path or 'the universe'}."
            doc = u.read_document(path)
        except CanonError as ex:
            raise StudioError(str(ex)) from ex
        if not doc.meta:
            return doc.body
        return Document(doc.meta, doc.body).dumps()

    def write_document(
        self, universe: str, path: str, body: str, meta: dict[str, Any] | None = None
    ) -> str:
        u = self.universe(universe)
        path = path.strip().strip("/")
        if path.startswith(_FROZEN_WHILE_RUNNING):
            self._not_running(universe, f"change {path}")
        if path.startswith("sessions/"):
            raise StudioError("session summaries are written by close_session")
        try:
            target = u.path_of(path)
            if meta is None and target.exists():
                meta = u.read_document(path).meta
            u.write_document(path, Document(meta or {}, body))
        except (CanonError, ValueError) as ex:
            raise StudioError(str(ex)) from ex
        out = f"Saved {path}."
        if path == CORE:
            words = u.core_words()
            out += f" The core has {words} words"
            if words > CORE_WORD_LIMIT:
                out += (
                    f", over the limit of {CORE_WORD_LIMIT}: it goes in front of every agent "
                    "call, so move background to bible/history.md or a place"
                )
            out += "."
        return out

    def create_character(
        self,
        universe: str,
        id: str,
        name: str,
        public: str,
        profile: str,
        arrival_day: int = 0,
        status: str = "active",
    ) -> str:
        u = self.universe(universe)
        self._not_running(universe, "add a character")
        if not _ID.match(id or ""):
            raise StudioError("a character id uses lowercase letters, digits and hyphens")
        if status not in get_args(CharacterStatus):
            raise StudioError(f"status must be one of {', '.join(get_args(CharacterStatus))}")
        if not public.strip():
            raise StudioError(
                "give the character a public line: what everybody in the world knows about "
                "them. The referee and the other characters only see that."
            )
        rel = f"characters/{id}.md"
        if u.canon.get_character(id) or u.path_of(rel).exists():
            raise StudioError(f"character {id!r} already exists")
        meta = {"id": id, "name": name, "public": public.strip()}
        with u.canon.transaction():
            u.canon.add_character(id, name, rel, arrival_day, status)  # type: ignore[arg-type]
            u.write_document(rel, Document(meta, profile))
        return (
            f"Created {name} ({id}), {status}, arriving on day {arrival_day}. "
            "Relate them to the cast with relate, or they stay isolated."
        )

    def relate(
        self,
        universe: str,
        a: str,
        b: str,
        type: str = "",
        day: int = 0,
        tension: str = "",
        past: str = "",
        end: bool = False,
    ) -> str:
        u = self.universe(universe)
        self._not_running(universe, "change relationships")
        try:
            if end:
                u.canon.end_relationship(a, b, day)
                return f"The relationship between {a} and {b} ends on day {day}."
            if not type.strip():
                raise StudioError("say what the relationship is (type)")
            r = u.canon.relate(a, b, type.strip(), day, tension.strip(), past.strip())
        except CanonError as ex:
            raise StudioError(str(ex)) from ex
        history = u.canon.relationship_history(a, b)
        out = f"{r.a} – {r.b}: {r.type} from day {r.from_day}"
        if r.tension:
            out += f"; tension: {r.tension}"
        out += "."
        if len(history) > 1:
            out += f" It has changed {len(history) - 1} time(s) before."
        return out

    # --------------------------------------------------------------- simulation

    def _engine(self, u: Universe, client: ChatClient) -> Engine:
        s = self.settings
        return Engine(
            u,
            client,
            load_rates(),
            s.agents_model,
            s.referee_model,
            max_concurrency=s.max_concurrency,
            clock=self._clock,
        )

    def _client(self) -> ChatClient:
        kwargs: dict[str, Any] = {"transport": self._transport}
        if self._sleep:
            kwargs["sleep"] = self._sleep
        return ChatClient(self.settings.agents_base_url, self.settings.agents_api_key, **kwargs)

    def _trial_ids(self, u: Universe) -> list[str]:
        base = u.root / "arcs" / "_trials"
        if not base.is_dir():
            return []
        return sorted((p.name for p in base.iterdir() if p.is_dir()), key=_natural)

    def _simulate(
        self,
        universe: str,
        *,
        trial: bool,
        arc_id: str | None,
        rounds: int,
        days_per_round: int,
        start_day: int | None,
        characters: list[str] | None,
        max_cost_usd: float | None,
    ) -> str:
        u = self.universe(universe)
        if not self.settings.agents_api_key:
            raise StudioError("AGENTS_API_KEY is not set in the server's .env")
        if not 1 <= rounds <= 12:
            raise StudioError("rounds goes from 1 to 12")
        if not 1 <= days_per_round <= 60:
            raise StudioError("days_per_round goes from 1 to 60")
        if not u.read_document(CORE).body.strip():
            raise StudioError("the bible core is empty; the agents would have no world")
        active = [c.id for c in u.canon.characters("active")]
        for cid in characters or []:
            if cid not in active:
                raise StudioError(f"{cid!r} is not an active character")
        if not (characters or active):
            raise StudioError("there are no active characters")
        start = u.canon.last_day() + 1 if start_day is None else start_day
        cap = self.settings.max_cost_per_operation if max_cost_usd is None else max_cost_usd

        if trial:
            arc_id = f"trial-{1 + max((_natural(t)[1] for t in self._trial_ids(u)), default=0)}"
        else:
            arc_id = arc_id or f"a{len(u.canon.arcs()) + 1}"
            if u.canon.get_arc(arc_id) or (u.root / "arcs" / arc_id).exists():
                raise StudioError(f"arc {arc_id!r} already exists")
            if u.canon.rounds() and start <= u.canon.last_day():
                raise StudioError(
                    f"the canon already reaches day {u.canon.last_day()}; start after it"
                )
        end = start + rounds * days_per_round - 1
        kind = "trial" if trial else "arc"
        description = f"{kind} {arc_id}, {rounds} round(s), days {start}–{end}"

        async def job(task: Task) -> tuple[TaskState, str]:
            def progress(event: str, spec: RoundSpec, spent: float) -> None:
                done = int(spec.id.rsplit("-r", 1)[1]) - (event == "start")
                task.progress(
                    f"{spec.id}, days {spec.start_day}–{spec.end_day}"
                    + (" (running)" if event == "start" else " (done)"),
                    done,
                    spent,
                )

            async with self._client() as client:
                out = await run_arc(
                    self._engine(u, client),
                    arc_id,
                    start,
                    rounds=rounds,
                    days_per_round=days_per_round,
                    characters=characters,
                    max_cost_usd=cap,
                    trial=trial,
                    on_progress=progress,
                )
            task.progress(spent=out.cost_usd, steps_done=len(out.rounds))
            lines = [
                f"{description}: {len(out.rounds)} of {rounds} round(s) done, ${out.cost_usd:.4f}."
            ]
            if trial:
                lines.append("Trial: nothing entered the canon.")
            for r in out.rounds:
                lines.append(
                    f"- {r.spec.id} (days {r.spec.start_day}–{r.spec.end_day}, "
                    f"{len(r.fact_ids)} facts, {len(r.thread_ids)} new threads"
                    + (f", no answer from {', '.join(r.failed)}" if r.failed else "")
                    + f"): {r.resolution.summary}"
                )
                for n in r.night:
                    done = len(n.resolution.facts)
                    lines.append(
                        f"  Night of day {n.day}, {n.agent}: "
                        + (
                            f"{len(n.turn.interventions)} intervention(s), {done} fact(s)."
                            if n.turn.interventions
                            else "nothing beyond the routine."
                        )
                    )
                for c in r.resolution.session_candidates:
                    lines.append(f"  Session worth playing: {c.character}, day {c.day}: {c.focus}")
            lines.append(
                f"Reports in {arc_folder(arc_id, trial)}/; read each one with round_summary."
            )
            if out.stopped:
                lines.append(f"Stopped at {out.stopped}")
                return "stopped", "\n".join(lines)
            return "done", "\n".join(lines)

        try:
            task = self.tasks.start(kind, universe, description, rounds, job)
        except RuntimeError as ex:
            raise StudioError(str(ex)) from ex
        return (
            f"Started {task.id}: {description}, with "
            f"{', '.join(characters or [c for c in active])} and a cost cap of ${cap:.2f}. "
            "Check it with task_status; a one-week round usually takes one to three minutes."
        )

    def run_trial(
        self,
        universe: str,
        rounds: int = 1,
        days_per_round: int = 7,
        start_day: int | None = None,
        characters: list[str] | None = None,
        max_cost_usd: float | None = None,
    ) -> str:
        if rounds > 2:
            raise StudioError("a trial is one or two rounds; use run_arc for more")
        return self._simulate(
            universe,
            trial=True,
            arc_id=None,
            rounds=rounds,
            days_per_round=days_per_round,
            start_day=start_day,
            characters=characters,
            max_cost_usd=max_cost_usd,
        )

    def run_arc(
        self,
        universe: str,
        arc_id: str | None = None,
        rounds: int = 4,
        days_per_round: int = 7,
        start_day: int | None = None,
        characters: list[str] | None = None,
        max_cost_usd: float | None = None,
    ) -> str:
        if arc_id is not None and (not _ID.match(arc_id) or arc_id.startswith("trial-")):
            raise StudioError("an arc id uses lowercase letters, digits and hyphens")
        return self._simulate(
            universe,
            trial=False,
            arc_id=arc_id,
            rounds=rounds,
            days_per_round=days_per_round,
            start_day=start_day,
            characters=characters,
            max_cost_usd=max_cost_usd,
        )

    def run_session(
        self,
        universe: str,
        character: str,
        day: int | None = None,
        focus: str = "",
        trial: bool = True,
        max_cost_usd: float | None = None,
    ) -> str:
        u = self.universe(universe)
        if not self.settings.agents_api_key:
            raise StudioError("AGENTS_API_KEY is not set in the server's .env")
        try:
            cfg = session_config(u)
        except CanonError as ex:
            raise StudioError(str(ex)) from ex
        c = u.canon.get_character(character)
        if c is None or c.status != "active":
            raise StudioError(f"{character!r} is not an active character")
        if character == cfg.listener:
            raise StudioError("the listener cannot hold a session with itself")
        day = max(u.canon.last_day(), 1) if day is None else day
        if day < 0:
            raise StudioError("the day cannot be negative")
        cap = self.settings.max_cost_per_operation if max_cost_usd is None else max_cost_usd
        kind = "session trial" if trial else "session"
        description = f"{kind} with {character} on day {day}"

        async def job(task: Task) -> tuple[TaskState, str]:
            meter = CostMeter(cap)
            task.progress(f"{character} talking with {cfg.listener}", 0, 0.0)
            async with self._client() as client:
                out = await run_session(
                    self._engine(u, client), character, day, meter, focus=focus, trial=trial
                )
            task.progress(spent=out.cost_usd, steps_done=1)
            rel = out.transcript.relative_to(u.root).as_posix()
            spoken = len([ln for ln in out.lines if not ln.ritual])
            lines = [
                f"{description}: {spoken} lines, ${out.cost_usd:.4f}.",
                out.resolution.summary,
                f"{len(out.resolution.facts)} fact(s)"
                + (" (trial: nothing entered the canon)." if trial else " entered the canon."),
                f"Transcript in {rel}; read it with read_document.",
            ]
            return "done", "\n".join(lines)

        try:
            task = self.tasks.start(kind, universe, description, 1, job)
        except RuntimeError as ex:
            raise StudioError(str(ex)) from ex
        return (
            f"Started {task.id}: {description}, cost cap ${cap:.2f}. Check it with "
            "task_status; a session usually takes two to five minutes."
        )

    def task_status(self, task_id: str = "") -> str:
        if not task_id:
            tasks = self.tasks.all()
            if not tasks:
                return "No tasks have run in this server."
            return "\n".join(f"- {t.id}: {t.universe}, {t.description}, {t.state}" for t in tasks)
        t = self.tasks.get(task_id)
        if t is None:
            raise StudioError(f"no task {task_id!r} in this server; tasks do not survive a restart")
        lines = [
            f"{t.id} ({t.universe}): {t.description}",
            f"State: {t.state} · {t.steps_done} of {t.total_steps} round(s) · ${t.spent_usd:.4f}",
            f"Started {t.started_at}" + (f", finished {t.finished_at}" if t.finished_at else ""),
        ]
        if t.state == "running" and t.current:
            lines.append(f"Now: {t.current}")
        if t.result:
            lines += ["", t.result]
        if t.error:
            lines += ["", f"Error: {t.error}"]
        return "\n".join(lines)

    def round_summary(self, universe: str, round: str = "") -> str:
        u = self.universe(universe)
        if not round:
            lines = []
            for a in u.canon.arcs():
                rounds = [r.id for r in u.canon.rounds(a.id)]
                lines.append(f"- {a.id} ({a.status}): {', '.join(rounds) or 'no rounds'}")
            for t in self._trial_ids(u):
                rs = sorted(
                    (
                        p.stem
                        for p in (u.root / "arcs" / "_trials" / t).glob("*.md")
                        if p.stem != "arc"
                    ),
                    key=_natural,
                )
                lines.append(f"- {t} (trial): {', '.join(rs) or 'no rounds'}")
            return "\n".join(lines) if lines else "No rounds yet."
        m = _ROUND.match(round)
        if not m:
            raise StudioError(f"{round!r} is not a round id (like a1-r2 or trial-1-r1)")
        arc = m["arc"]
        path = f"{arc_folder(arc, arc.startswith('trial-'))}/{round}.md"
        try:
            return u.read_document(path).body
        except CanonError as ex:
            raise StudioError(f"no report for {round}") from ex


def _natural(text: str) -> tuple[str, int]:
    m = re.match(r"^(.*?)(\d+)$", text)
    return (m[1], int(m[2])) if m else (text, 0)
