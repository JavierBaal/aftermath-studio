"""Rounds and arcs: the characters act, the referee turns it into canon.

A round covers a few in-world days. Every active character decides one to three
actions from what they know when the round starts; the referee then decides what
really happened, who knows it, and what was discarded and why. All of it is written to
the canon in one transaction, and a readable report goes to ``arcs/<arc>/<round>.md``.

A trial (US-36) runs the same way on a throwaway copy of the canon: the reports are
kept under ``arcs/_trials/`` so they can be read, but nothing reaches the canon.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from aftermath.canon import Canon, Universe
from aftermath.harness import (
    AgentFailed,
    CapReached,
    Caps,
    ChatClient,
    CostMeter,
    Prefix,
    Rates,
    RoundAborted,
    agent_tools,
    run_agent,
    run_batch,
)

from . import report
from .agents import knowledge, profile_text, referee_secrets, special_agents
from .models import CharacterTurn, RoundResolution
from .prompts import character_role, referee_role, special_role

MAX_FACTS_SHOWN = 40
MAX_CANON_FOR_REFEREE = 80


@dataclass
class Engine:
    universe: Universe
    client: ChatClient
    rates: Rates
    character_model: str
    referee_model: str
    max_concurrency: int = 8
    # Output caps are generous on purpose: models that reason before answering count
    # that reasoning as output, and a cut-off answer costs a whole extra turn. The cost
    # cap is what limits spending.
    character_caps: Caps = field(default_factory=lambda: Caps(max_turns=4, max_output_tokens=8192))
    # The referee answers for the whole cast at once: with a dozen characters its
    # reasoning alone can pass 16k tokens, and one validation slip should not lose the
    # round, so it gets more room and two chances to fix its answer.
    referee_caps: Caps = field(
        default_factory=lambda: Caps(max_turns=3, max_output_tokens=32768, max_retries=2)
    )
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    @property
    def language(self) -> str:
        return self.universe.config.get("story_language", "en")

    @property
    def max_facts(self) -> int:
        return int((self.universe.config.get("settings") or {}).get("max_facts_per_round") or 8)

    @property
    def max_threads(self) -> int:
        return int((self.universe.config.get("settings") or {}).get("max_threads_per_round") or 3)

    def core(self) -> str:
        return self.universe.read_document("bible/core.md").body


@dataclass
class RoundSpec:
    id: str
    arc: str
    start_day: int
    end_day: int
    characters: list[str]

    @property
    def as_of(self) -> int:
        """Characters decide from what they know the day before the round starts."""
        return max(self.start_day - 1, 0)


@dataclass
class RoundOutcome:
    spec: RoundSpec
    turns: dict[str, CharacterTurn]
    failed: dict[str, str]
    resolution: RoundResolution
    fact_ids: dict[str, str]
    thread_ids: list[str]
    cost_usd: float
    report: Path
    trial: bool


@dataclass
class ArcOutcome:
    arc: str
    rounds: list[RoundOutcome]
    cost_usd: float
    trial: bool
    stopped: str = ""


# ----------------------------------------------------------------------- tasks


def character_task(state: Universe, cid: str, spec: RoundSpec) -> str:
    canon = state.canon
    me = canon.get_character(cid)
    facts = knowledge(state, cid, spec.as_of)
    shown = facts[-MAX_FACTS_SHOWN:]
    lines = [f"# Round {spec.id}: days {spec.start_day} to {spec.end_day}", ""]
    lines.append(f"## What {me.name} knows (as of day {spec.as_of})")
    if len(facts) > len(shown):
        lines.append(f"(The {len(shown)} most recent of {len(facts)}; call what_i_know for all.)")
    lines += [f"- [{f.id}] day {f.day}: {f.text} ({f.how}, day {f.since_day})" for f in shown] or [
        "- Nothing beyond the bible and your profile."
    ]
    lines += ["", "## Relationships"]
    rels = canon.relationships(character=cid, day=spec.as_of)
    for r in rels:
        other = canon.get_character(r.b if r.a == cid else r.a)
        lines.append(
            f"- {other.name} ({other.id}): {r.type}"
            + (f"; tension: {r.tension}" if r.tension else "")
        )
    if not rels:
        lines.append("- None on record.")
    lines += ["", "## Other people in this world"]
    lines += [_who(state, o.id, o.name) for o in _others(canon, cid, spec)] or [
        "- Nobody else yet."
    ]
    agent = special_agents(state).get(cid)
    if agent and agent.directive:
        lines += ["", "## Right now", agent.directive]
    lines += [
        "",
        "## Your task",
        (
            f"Decide what {me.name} does between day {spec.start_day} and day {spec.end_day}: one to "
            "three actions, each on a day in that range. Refer to people by the ids above and to "
            "facts by their ids."
        ),
    ]
    return "\n".join(lines)


def _who(state: Universe, cid: str, name: str) -> str:
    public = state.public_description(cid)
    return f"- {cid}: {name}" + (f". {public}" if public else "")


def _others(canon: Canon, cid: str, spec: RoundSpec):
    return [
        c
        for c in canon.characters()
        if c.id != cid and c.arrival_day <= spec.end_day and c.status != "retired"
    ]


def validate_turn(
    state: Universe, cid: str, spec: RoundSpec
) -> Callable[[CharacterTurn], list[str]]:
    canon = state.canon
    others = {c.id for c in _others(canon, cid, spec)}
    known = {f.id for f in knowledge(state, cid, spec.as_of)}

    def check(turn: CharacterTurn) -> list[str]:
        problems = []
        for n, a in enumerate(turn.actions, 1):
            if not spec.start_day <= a.day <= spec.end_day:
                problems.append(
                    f"action {n}: day {a.day} is outside days {spec.start_day}-{spec.end_day}"
                )
            for who in a.with_characters:
                if who not in others:
                    problems.append(f"action {n}: there is no other character with id {who!r}")
            for t in a.tells:
                if t.fact_id not in known:
                    problems.append(f"action {n}: you do not know a fact {t.fact_id!r}")
                for who in t.to:
                    if who not in others:
                        problems.append(f"action {n}: cannot tell {who!r}, no such character")
        return problems

    return check


def action_lines(turns: dict[str, CharacterTurn], state: Universe) -> tuple[list[str], set[str]]:
    lines, ids = [], set()
    agents = special_agents(state)
    for cid, turn in turns.items():
        c = state.canon.get_character(cid)
        hidden = " (acts in secret)" if cid in agents and agents[cid].hidden else ""
        lines += ["", f"### {c.name} ({cid}){hidden}", f"Intent: {turn.intent}"]
        for n, a in enumerate(turn.actions, 1):
            aid = f"{cid}/{n}"
            ids.add(aid)
            line = f"- [{aid}] day {a.day}, {a.where}"
            if a.with_characters:
                line += f", with {', '.join(a.with_characters)}"
            line += f": {a.what}"
            if a.said_aloud:
                line += f' Says aloud: "{a.said_aloud}"'
            for t in a.tells:
                line += f" Tells {t.fact_id} to {', '.join(t.to)}."
            lines.append(line)
    return lines, ids


def referee_task(
    state: Universe, spec: RoundSpec, turns: dict[str, CharacterTurn], absent: list[str]
) -> tuple[str, set[str]]:
    canon = state.canon
    lines = [f"# Round {spec.id}: days {spec.start_day} to {spec.end_day}", "", "## Characters"]
    lines.append("Their public descriptions are canon: what everybody in the world knows.")
    for c in canon.characters():
        if c.arrival_day <= spec.end_day:
            public = state.public_description(c.id)
            lines.append(
                f"- {c.id}: {c.name} ({c.status}, in the world from day {c.arrival_day})"
                + (f". {public}" if public else "")
            )
    facts = canon.facts(until_day=spec.as_of)
    shown = facts[-MAX_CANON_FOR_REFEREE:]
    lines += ["", f"## Canon so far (facts up to day {spec.as_of}; {len(shown)} of {len(facts)})"]
    for f in shown:
        knowers = ", ".join(
            f"{k.character} ({k.since_day})" for k in canon.who_knows(f.id, spec.as_of)
        )
        lines.append(f"- [{f.id}] day {f.day}: {f.text} Known by: {knowers or 'nobody'}.")
    if not shown:
        lines.append("- Nothing yet.")
    threads = canon.threads()
    if threads:
        lines += ["", "## Open threads"] + [f"- [{t.id}] {t.description}" for t in threads]
    acts, ids = action_lines(turns, state)
    lines += ["", "## What the characters did"] + acts
    if absent:
        lines += ["", "## Characters who did not act this round", *(f"- {a}" for a in absent)]
    agents = special_agents(state)
    secret = [cid for cid in turns if cid in agents and agents[cid].hidden]
    if secret:
        lines += [
            "",
            "## Secret actions",
            (
                f"{', '.join(secret)} act in secret. Their actions can become facts like any "
                "other, but the other characters perceive only the effects (a price that "
                "changed, a message that arrived late, a fault that was fixed in time). Nobody "
                "but the author knows who was behind it unless a fact of this round shows how "
                "someone found out. Write the facts so the authorship stays where it belongs."
            ),
        ]
    lines += [
        "",
        "## Your task",
        (
            f"Turn these actions into canon following your rules. Every day you give must be "
            f"between {spec.start_day} and {spec.end_day}. Use the action ids and character ids "
            "exactly as written."
        ),
    ]
    return "\n".join(lines), ids


def validate_resolution(
    state: Universe, spec: RoundSpec, action_ids: set[str], max_facts: int, max_threads: int = 3
) -> Callable[[RoundResolution], list[str]]:
    canon = state.canon
    present = {c.id: c for c in canon.characters() if c.arrival_day <= spec.end_day}

    def check(r: RoundResolution) -> list[str]:
        p = []
        if len(r.facts) > max_facts:
            p.append(f"{len(r.facts)} facts; the limit is {max_facts}")
        keys = [f.key for f in r.facts]
        if len(keys) != len(set(keys)):
            p.append("fact keys must be unique")
        cited = set()
        for f in r.facts:
            if not spec.start_day <= f.day <= spec.end_day:
                p.append(f"fact {f.key}: day {f.day} is outside the round")
            for a in f.from_actions:
                if a not in action_ids:
                    p.append(f"fact {f.key}: unknown action {a!r}")
            cited.update(f.from_actions)
            for w in f.known_by:
                if w.character not in present:
                    p.append(f"fact {f.key}: unknown character {w.character!r}")
                if not f.day <= w.since_day <= spec.end_day:
                    p.append(f"fact {f.key}: {w.character} cannot know it from day {w.since_day}")
        discarded = {d.action_id for d in r.discarded}
        for d in discarded - action_ids:
            p.append(f"discarded: unknown action {d!r}")
        both = cited & discarded
        if both:
            p.append(
                f"actions both used in a fact and discarded: {', '.join(sorted(both))}; "
                "discard only actions that did not happen"
            )
        missing = action_ids - cited - discarded
        if missing:
            p.append(f"actions neither used nor discarded: {', '.join(sorted(missing))}")
        for c in r.conflicts:
            for a in c.between:
                if a not in action_ids:
                    p.append(f"conflict: unknown action {a!r}")
        for le in r.learned:
            fact = canon.get_fact(le.fact_id)
            if fact is None or fact.status != "active":
                p.append(f"learned: no canon fact {le.fact_id!r}")
            elif le.since_day < max(fact.day, spec.start_day) or le.since_day > spec.end_day:
                p.append(f"learned: {le.character} cannot learn {le.fact_id} on day {le.since_day}")
            if le.character not in present:
                p.append(f"learned: unknown character {le.character!r}")
        open_ids = {t.id for t in canon.threads()}
        for ct in r.closed_threads:
            if ct.thread_id not in open_ids:
                p.append(f"closed_threads: {ct.thread_id!r} is not an open thread")
        if len(r.open_threads) > max_threads:
            p.append(f"{len(r.open_threads)} new threads; the limit is {max_threads}")
        return p

    return check


# ----------------------------------------------------------------------- round


async def run_round(
    engine: Engine,
    spec: RoundSpec,
    meter: CostMeter,
    *,
    state: Universe | None = None,
    trial: bool = False,
) -> RoundOutcome:
    """Run one round. ``state`` is where the canon is read and written (the real
    universe by default, a scratch copy in a trial); costs are always logged in the
    real canon."""
    state = state or engine.universe
    log = engine.universe.canon
    spent_before = meter.spent
    core = engine.core()
    char_role = character_role(engine.language)

    agents = special_agents(state)

    def job(cid: str):
        profile = profile_text(state, cid)
        agent = agents.get(cid)
        role = special_role(engine.language, agent.hidden) if agent else char_role
        known = (lambda: knowledge(state, cid, spec.as_of)) if agent else None

        async def go() -> CharacterTurn:
            result = await run_agent(
                client=engine.client,
                rates=engine.rates,
                model=(agent.model if agent and agent.model else engine.character_model),
                prefix=Prefix(role, core, profile),
                task=character_task(state, cid, spec),
                output_model=CharacterTurn,
                tools=agent_tools(
                    state,
                    cid,
                    spec.as_of,
                    knowledge_in_task=True,
                    facts_cut=len(knowledge(state, cid, spec.as_of)) > MAX_FACTS_SHOWN,
                    known=known,
                    own_profile=profile if agent else None,
                ),
                caps=engine.character_caps,
                meter=meter,
                canon=log,
                actor=cid,
                operation=spec.id,
                validate=validate_turn(state, cid, spec),
                clock=engine.clock,
            )
            return result.output

        return go

    log.log_event(
        "round_start", "engine", {"round": spec.id, "trial": trial, "characters": spec.characters}
    )
    batch = await run_batch(
        {cid: job(cid) for cid in spec.characters},
        max_concurrency=engine.max_concurrency,
        canon=log,
        operation=spec.id,
    )
    turns = {cid: batch.results[cid] for cid in spec.characters if cid in batch.results}
    absent = [f"{cid}: no answer ({reason[:120]})" for cid, reason in batch.failed.items()]

    task, action_ids = referee_task(state, spec, turns, absent)
    ref = await run_agent(
        client=engine.client,
        rates=engine.rates,
        model=engine.referee_model,
        prefix=Prefix(
            referee_role(engine.language, engine.max_facts, engine.max_threads),
            core,
            secret=referee_secrets(state),
        ),
        task=task,
        output_model=RoundResolution,
        caps=engine.referee_caps,
        meter=meter,
        canon=log,
        actor="referee",
        operation=spec.id,
        validate=validate_resolution(state, spec, action_ids, engine.max_facts, engine.max_threads),
        clock=engine.clock,
    )
    resolution = ref.output

    canon = state.canon
    fact_ids: dict[str, str] = {}
    thread_ids: list[str] = []
    with canon.transaction():
        for nf in resolution.facts:
            fact = canon.add_fact(nf.text, nf.day, "simulation", source=spec.id)
            fact_ids[nf.key] = fact.id
            for w in nf.known_by:
                canon.grant_knowledge(w.character, fact.id, w.since_day, w.how)
        for le in resolution.learned:
            canon.grant_knowledge(le.character, le.fact_id, le.since_day, le.how)
        for ct in resolution.closed_threads:
            canon.close_thread(ct.thread_id, spec.end_day, closed_in=f"{spec.id}: {ct.how}")
        for t in resolution.open_threads:
            thread_ids.append(canon.open_thread(t, spec.end_day, opened_in=spec.id).id)
        if canon.get_arc(spec.arc) is None:
            canon.create_arc(spec.arc, spec.start_day, spec.end_day)
        canon.record_round(spec.id, spec.arc, spec.start_day, spec.end_day, spec.characters, "done")

    cost = meter.spent - spent_before
    path = report.write_round(
        engine.universe, spec, turns, batch.failed, resolution, fact_ids, cost, trial
    )
    log.log_event(
        "round_done",
        "engine",
        {
            "round": spec.id,
            "trial": trial,
            "facts": list(fact_ids.values()),
            "failed": list(batch.failed),
            "cost_usd": round(cost, 6),
        },
    )
    return RoundOutcome(
        spec, turns, dict(batch.failed), resolution, fact_ids, thread_ids, cost, path, trial
    )


# ------------------------------------------------------------------------- arc


async def run_arc(
    engine: Engine,
    arc_id: str,
    start_day: int,
    *,
    rounds: int = 4,
    days_per_round: int = 7,
    characters: list[str] | None = None,
    max_cost_usd: float = 1.0,
    trial: bool = False,
    on_progress: Callable[[str, RoundSpec, float], None] | None = None,
) -> ArcOutcome:
    """Simulate ``rounds`` consecutive rounds. A failure stops the arc where it is: the
    rounds already done stay in the canon (or in the trial's reports).

    ``on_progress`` is called with ``"start"`` before each round and ``"done"`` after
    it, together with the round and what has been spent so far (USD)."""
    report_progress = on_progress or (lambda *_: None)
    universe = engine.universe
    meter = CostMeter(max_cost_usd)
    end_day = start_day + rounds * days_per_round - 1
    scratch_dir = None
    if trial:
        scratch_dir = tempfile.TemporaryDirectory(prefix="aftermath-trial-")
        state = Universe(
            universe.root,
            universe.config,
            universe.canon.scratch_copy(Path(scratch_dir.name) / "canon.db"),
        )
    else:
        if start_day <= universe.canon.last_day() and universe.canon.rounds():
            raise ValueError(
                f"the canon already reaches day {universe.canon.last_day()}; start after it"
            )
        universe.canon.create_arc(arc_id, start_day, end_day)
        state = universe

    outcome = ArcOutcome(arc_id, [], 0.0, trial)
    try:
        for n in range(rounds):
            first = start_day + n * days_per_round
            last = first + days_per_round - 1
            who = characters or [
                c.id for c in state.canon.characters("active") if c.arrival_day <= last
            ]
            spec = RoundSpec(f"{arc_id}-r{n + 1}", arc_id, first, last, who)
            report_progress("start", spec, meter.spent)
            try:
                outcome.rounds.append(
                    await run_round(engine, spec, meter, state=state, trial=trial)
                )
                report_progress("done", spec, meter.spent)
            except (RoundAborted, AgentFailed, CapReached) as ex:
                outcome.stopped = f"{spec.id}: {type(ex).__name__}: {ex}"
                universe.canon.log_event(
                    "round_failed", "engine", {"round": spec.id, "reason": str(ex)[:500]}
                )
                break
    finally:
        outcome.cost_usd = meter.spent
        if trial:
            state.canon.close()
            scratch_dir.cleanup()

    if not trial:
        summary = "\n\n".join(f"{r.spec.id}: {r.resolution.summary}" for r in outcome.rounds)
        if not outcome.stopped:
            universe.canon.finish_arc(arc_id, "done", summary)
        universe.commit(f"Simulate arc {arc_id}" + (" (stopped early)" if outcome.stopped else ""))
    report.write_arc(universe, outcome)
    return outcome
