"""Sessions: a private conversation between one character and a special agent.

Some worlds are told through one-to-one conversations: a confession, a therapy session,
a daily log. A universe declares them in ``universe.yaml``::

    sessions:
      listener: alma                 # a special agent (see aftermath.engine.agents)
      opening: ["Alma, ¿estás ahí?", "Siempre. Registro privado abierto. Te escucho."]
      closing: ["Cierra registro.", "Registro cifrado y cerrado. Descansa."]
      max_exchanges: 8
      max_facts: 3                   # what the referee may record from one session
      max_threads: 1

The visitor and the listener are two agents that speak in turns, each from what it
knows, until the visitor closes or the exchanges run out. Then the referee turns what
was said into facts that only the two of them know: what the listener asked enters the
visitor's memory and weighs on their next round.

The transcript is written to ``episodes/sessions/`` (``episodes/_trials/sessions/`` in a
trial, which writes nothing to the canon).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from aftermath.canon import CanonError, Document, Universe
from aftermath.harness import Caps, CostMeter, Prefix, run_agent

from . import records
from .agents import knowledge, profile_text, referee_secrets, special_agents
from .config import pacing, session_config
from .models import ListenerLine, SessionResolution, VisitorLine
from .prompts import listener_role, session_referee_role, visitor_role
from .rounds import MAX_FACTS_SHOWN, Engine

LINE_CAPS = Caps(max_turns=2, max_output_tokens=8192)
REFEREE_CAPS = Caps(max_turns=3, max_output_tokens=16384, max_retries=2)


@dataclass
class Line:
    speaker: str  # character id
    says: str
    private: str = ""
    ritual: bool = False


@dataclass
class SessionOutcome:
    visitor: str
    listener: str
    day: int
    lines: list[Line]
    resolution: SessionResolution
    fact_ids: dict[str, str]
    thread_ids: list[str]
    cost_usd: float
    transcript: Path
    trial: bool
    closed_by_visitor: bool = field(default=True)


# ----------------------------------------------------------------------- tasks


def _transcript(state: Universe, lines: list[Line]) -> list[str]:
    if not lines:
        return ["(Nothing said yet.)"]
    return [f"{state.canon.get_character(ln.speaker).name}: {ln.says}" for ln in lines]


def _facts(state: Universe, cid: str, day: int) -> list[str]:
    facts = knowledge(state, cid, day)
    shown = facts[-MAX_FACTS_SHOWN:]
    out = [f"- [{f.id}] day {f.day}: {f.text}" for f in shown]
    if len(facts) > len(shown):
        out.insert(0, f"(The {len(shown)} most recent of {len(facts)}.)")
    return out or ["- Nothing beyond the bible and your profile."]


def _relationship(state: Universe, a: str, b: str, day: int) -> str:
    for r in state.canon.relationships(character=a, day=day):
        if b in (r.a, r.b):
            return f"{r.type}" + (f"; tension: {r.tension}" if r.tension else "")
    return "no particular relationship"


def visitor_task(
    state: Universe,
    visitor: str,
    listener: str,
    day: int,
    focus: str,
    lines: list[Line],
    last: bool,
) -> str:
    canon = state.canon
    me, other = canon.get_character(visitor), canon.get_character(listener)
    out = [f"# Session on day {day}: {me.name} talks with {other.name}", ""]
    out += ["## Who you are talking to", f"{other.name}. {state.public_description(listener)}"]
    out += ["", f"## What {me.name} knows (as of day {day})", *_facts(state, visitor, day)]
    rels = canon.relationships(character=visitor, day=day)
    out += ["", "## Relationships"]
    for r in rels:
        o = canon.get_character(r.b if r.a == visitor else r.a)
        out.append(
            f"- {o.name} ({o.id}): {r.type}" + (f"; tension: {r.tension}" if r.tension else "")
        )
    if not rels:
        out.append("- None on record.")
    past = records.notes(canon, character=visitor, start=max(day - 7, 0), end=day - 1)
    if past:
        out += ["", f"## What you told {other.name} lately"]
        out += [records.note_line(n, with_kept_back=True) for n in past]
    if focus:
        out += ["", "## On your mind today", focus]
    out += ["", "## The session so far", *_transcript(state, lines), "", "## Your task"]
    out.append(
        "This is your last line: say goodbye in your own way and set close to true."
        if last
        else f"Say {me.name}'s next words to {other.name}."
    )
    return "\n".join(out)


def listener_task(state: Universe, visitor: str, listener: str, day: int, lines: list[Line]) -> str:
    canon = state.canon
    me, other = canon.get_character(listener), canon.get_character(visitor)
    agent = special_agents(state)[listener]
    out = [f"# Session on day {day}: {me.name} listens to {other.name}", ""]
    out += [
        "## Who is talking to you",
        f"{other.name} ({visitor}). {state.public_description(visitor)}",
        f"To you: {_relationship(state, listener, visitor, day)}.",
    ]
    out += ["", f"## What {me.name} knows (as of day {day})", *_facts(state, listener, day)]
    past = records.notes(canon, character=visitor, start=max(day - 7, 0), end=day - 1)
    if past:
        out += ["", f"## What {other.name} told you in recent sessions"]
        out += [records.note_line(n, with_kept_back=False) for n in past]
    if agent.directive:
        out += ["", "## Right now", agent.directive]
    out += ["", "## The session so far", *_transcript(state, lines), "", "## Your task"]
    out.append(f"Say {me.name}'s next words to {other.name}.")
    return "\n".join(out)


def referee_session_task(
    state: Universe, visitor: str, listener: str, day: int, lines: list[Line]
) -> str:
    canon = state.canon
    v, li = canon.get_character(visitor), canon.get_character(listener)
    out = [f"# Session on day {day} between {v.name} ({visitor}) and {li.name} ({listener})", ""]
    out += [f"## What {v.name} already knew", *_facts(state, visitor, day)]
    out += ["", "## What was said", *_transcript(state, lines)]
    thoughts = [
        f'- {canon.get_character(ln.speaker).name}, after saying "{ln.says[:80]}": {ln.private}'
        for ln in lines
        if ln.private
    ]
    if thoughts:
        out += ["", "## What they thought and did not say (for you only)", *thoughts]
    pace = pacing(state)
    if pace:
        out += ["", "## Pace (from the authors)", pace]
    out += [
        "",
        "## Your task",
        f"Turn this session into canon following your rules. Every fact is dated day {day}.",
    ]
    return "\n".join(out)


# ----------------------------------------------------------------------- run


async def run_session(
    engine: Engine,
    visitor: str,
    day: int,
    meter: CostMeter,
    *,
    focus: str = "",
    trial: bool = False,
) -> SessionOutcome:
    state = engine.universe
    canon = state.canon
    cfg = session_config(state)
    listener = cfg.listener
    me = canon.get_character(visitor)
    if me is None or me.status != "active":
        raise CanonError(f"{visitor!r} is not an active character")
    if visitor == listener:
        raise CanonError("the listener cannot hold a session with itself")
    if day < 0:
        raise CanonError("the day cannot be negative")

    operation = f"session-d{day}-{visitor}"
    spent_before = meter.spent
    core = engine.core()
    agent = special_agents(state)[listener]
    v_prefix = Prefix(visitor_role(engine.language), core, profile_text(state, visitor))
    l_prefix = Prefix(listener_role(engine.language), core, profile_text(state, listener))
    l_model = agent.model or engine.character_model

    lines: list[Line] = []
    if cfg.opening:
        lines += [
            Line(visitor, cfg.opening[0], ritual=True),
            Line(listener, cfg.opening[1], ritual=True),
        ]
    canon.log_event("session_start", "engine", {"session": operation, "trial": trial})

    closed = False
    for n in range(1, cfg.max_exchanges + 1):
        said = await run_agent(
            client=engine.client,
            rates=engine.rates,
            model=engine.character_model,
            prefix=v_prefix,
            task=visitor_task(state, visitor, listener, day, focus, lines, n == cfg.max_exchanges),
            output_model=VisitorLine,
            caps=LINE_CAPS,
            meter=meter,
            canon=canon,
            actor=visitor,
            operation=operation,
            clock=engine.clock,
        )
        says = said.output.says.strip()
        if cfg.closing and (said.output.close or n == cfg.max_exchanges):
            says = _without_ritual(says, cfg.closing[0])
        if says:
            lines.append(Line(visitor, says, said.output.private.strip()))
        if said.output.close or n == cfg.max_exchanges:
            closed = said.output.close
            break
        heard = await run_agent(
            client=engine.client,
            rates=engine.rates,
            model=l_model,
            prefix=l_prefix,
            task=listener_task(state, visitor, listener, day, lines),
            output_model=ListenerLine,
            caps=LINE_CAPS,
            meter=meter,
            canon=canon,
            actor=listener,
            operation=operation,
            clock=engine.clock,
        )
        lines.append(Line(listener, heard.output.says.strip(), heard.output.private.strip()))
    if cfg.closing:
        lines += [
            Line(visitor, cfg.closing[0], ritual=True),
            Line(listener, cfg.closing[1], ritual=True),
        ]

    def check(r: SessionResolution) -> list[str]:
        p = []
        if len(r.facts) > cfg.max_facts:
            p.append(f"{len(r.facts)} facts; the limit is {cfg.max_facts}")
        if len(r.open_threads) > cfg.max_threads:
            p.append(f"{len(r.open_threads)} new threads; the limit is {cfg.max_threads}")
        keys = [f.key for f in r.facts]
        if len(keys) != len(set(keys)):
            p.append("fact keys must be unique")
        return p

    ref = await run_agent(
        client=engine.client,
        rates=engine.rates,
        model=engine.referee_model,
        prefix=Prefix(
            session_referee_role(engine.language, cfg.max_facts, cfg.max_threads),
            core,
            secret=referee_secrets(state),
        ),
        task=referee_session_task(state, visitor, listener, day, lines),
        output_model=SessionResolution,
        caps=REFEREE_CAPS,
        meter=meter,
        canon=canon,
        actor="referee",
        operation=operation,
        validate=check,
        clock=engine.clock,
    )
    resolution = ref.output

    fact_ids: dict[str, str] = {}
    thread_ids: list[str] = []
    if not trial:
        with canon.transaction():
            for f in resolution.facts:
                fact = canon.add_fact(f.text, day, "simulation", source=operation)
                fact_ids[f.key] = fact.id
                canon.grant_knowledge(visitor, fact.id, day, f.how_visitor)
                canon.grant_knowledge(listener, fact.id, day, f.how_listener)
            for t in resolution.open_threads:
                thread_ids.append(canon.open_thread(t, day, opened_in=operation).id)
            # The played session replaces that day's routine note, so the listener
            # remembers it in the next sessions and rounds.
            records.log_note(
                canon, records.Note(visitor, day, resolution.summary, source=operation)
            )

    cost = meter.spent - spent_before
    path = write_transcript(state, visitor, listener, day, lines, resolution, fact_ids, cost, trial)
    canon.log_event(
        "session_done",
        "engine",
        {
            "session": operation,
            "trial": trial,
            "facts": list(fact_ids.values()),
            "cost_usd": round(cost, 6),
        },
    )
    if not trial:
        state.commit(f"Session {operation}")
    return SessionOutcome(
        visitor, listener, day, lines, resolution, fact_ids, thread_ids, cost, path, trial, closed
    )


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _without_ritual(says: str, ritual: str) -> str:
    """The visitor's last words without the closing ritual, which is added after them:
    a visitor who says it anyway would say it twice."""
    target = _norm(ritual)
    if not target:
        return says
    parts = says.split()
    size = len(ritual.split())
    for cut in range(len(parts)):
        tail = parts[cut:]
        # The ritual, perhaps followed by a word or two ("Cierra registro, Alma.").
        if len(tail) <= size + 2 and _norm(" ".join(tail[:size])) == target:
            return " ".join(parts[:cut]).rstrip(" ,;:—-")
    return says


def session_folder(trial: bool) -> str:
    return "episodes/_trials/sessions" if trial else "episodes/sessions"


def write_transcript(
    state: Universe,
    visitor: str,
    listener: str,
    day: int,
    lines: list[Line],
    resolution: SessionResolution,
    fact_ids: dict[str, str],
    cost: float,
    trial: bool,
) -> Path:
    folder = session_folder(trial)
    base = f"d{day:03d}-{visitor}"
    rel, n = f"{folder}/{base}.md", 1
    while state.path_of(rel).exists():
        n += 1
        rel = f"{folder}/{base}-{n}.md"
    name = lambda cid: state.canon.get_character(cid).name
    body = [f"# {name(visitor)} · day {day}", "", resolution.summary, "", "## Session", ""]
    body += [f"**{name(ln.speaker)}:** {ln.says}" + "\n" for ln in lines]
    thoughts = [ln for ln in lines if ln.private]
    if thoughts:
        body += ["## Not said", ""]
        body += [f"- **{name(ln.speaker)}** ({ln.says[:60]}…): {ln.private}" for ln in thoughts]
        body.append("")
    body += ["## Canon" + (" (trial: nothing entered)" if trial else ""), ""]
    body += [f"- **{fact_ids.get(f.key, f.key)}** · {f.text}" for f in resolution.facts] or [
        "No new facts."
    ]
    if resolution.open_threads:
        body += ["", "**New open threads**", ""] + [f"- {t}" for t in resolution.open_threads]
    meta = {
        "title": f"{name(visitor)}, day {day}",
        "visitor": visitor,
        "listener": listener,
        "day": day,
        "trial": trial,
        "cost_usd": round(cost, 4),
    }
    return state.write_document(rel, Document(meta, "\n".join(body) + "\n"))
