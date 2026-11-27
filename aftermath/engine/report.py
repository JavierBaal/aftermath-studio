"""Readable reports of rounds and arcs, for the author and for Claude.

Each round leaves ``<round>.md`` (what each character did, including their private
thoughts, what the referee accepted, merged and discarded, and why) and ``<round>.json``
(the same material, raw). Trials go under ``arcs/_trials/``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from aftermath.canon import Document, Universe

from .models import CharacterTurn, RoundResolution

if TYPE_CHECKING:
    from .rounds import ArcOutcome, NightOutcome, RoundSpec


def arc_folder(arc: str, trial: bool) -> str:
    return f"arcs/_trials/{arc}" if trial else f"arcs/{arc}"


def _unquote(text: str) -> str:
    """Models often quote the words themselves; the report adds its own quotes."""
    t = text.strip()
    while len(t) > 1 and t[0] + t[-1] in ("«»", '""', "''", "“”", "‘’"):
        t = t[1:-1].strip()
    return t


def _name(universe: Universe, cid: str) -> str:
    c = universe.canon.get_character(cid)
    return c.name if c else cid


def write_round(
    universe: Universe,
    spec: RoundSpec,
    turns: dict[str, CharacterTurn],
    failed: dict[str, str],
    resolution: RoundResolution,
    fact_ids: dict[str, str],
    cost: float,
    trial: bool,
    *,
    night: list[NightOutcome] | None = None,
) -> Path:
    night = night or []
    folder = arc_folder(spec.arc, trial)
    out = [f"# {spec.id} · days {spec.start_day}–{spec.end_day}", "", resolution.summary, ""]

    out += ["## Canon", ""]
    if not resolution.facts:
        out.append("No new facts.")
    for f in resolution.facts:
        fid = fact_ids.get(f.key, f.key)
        knowers = "; ".join(
            f"{_name(universe, w.character)} (day {w.since_day}, {w.how})" for w in f.known_by
        )
        out.append(
            f"- **{fid}** · day {f.day} · {f.text}  \n  Known by: {knowers}. From: {', '.join(f.from_actions)}."
        )
    if resolution.learned:
        out += ["", "**Learnt this round**", ""]
        out += [
            f"- {_name(universe, le.character)} learns {le.fact_id} on day {le.since_day} ({le.how})."
            for le in resolution.learned
        ]
    if resolution.open_threads:
        out += ["", "**New open threads**", ""] + [f"- {t}" for t in resolution.open_threads]
    if resolution.closed_threads:
        out += ["", "**Closed threads**", ""]
        out += [f"- {c.thread_id}: {c.how}" for c in resolution.closed_threads]

    if resolution.conflicts:
        out += ["", "## Conflicts", ""]
        out += [
            f"- {', '.join(c.between)}: {c.decision} *({c.reason})*" for c in resolution.conflicts
        ]
    if resolution.discarded:
        out += ["", "## Discarded", ""]
        out += [f"- {d.action_id}: {d.reason}" for d in resolution.discarded]

    for n in night:
        who = _name(universe, n.agent)
        out += ["", f"## Night of day {n.day}: {who}", "", f"*{n.turn.intent}*", ""]
        if not n.turn.interventions:
            out.append("No interventions beyond the routine.")
        for i, x in enumerate(n.turn.interventions, 1):
            when = f" **Set up for:** {x.when}." if x.when.strip() else ""
            out.append(
                f"{i}. {x.means}: {x.what} Perceived: {x.perceived} *(log: {x.logged_as})*{when}"
            )
        for f in n.resolution.facts:
            fid = n.fact_ids.get(f.key, f.key)
            knowers = "; ".join(f"{_name(universe, w.character)} ({w.how})" for w in f.known_by)
            out.append(f"- **{fid}** · {f.text}  \n  Known by: {knowers}.")
        for d in n.resolution.discarded:
            out.append(f"- Discarded {d.action_id}: {d.reason}")
        out += ["", f"> {n.turn.private}"]

    if resolution.session_candidates:
        out += ["", "## Sessions worth playing", ""]
        out += [
            f"- **{_name(universe, c.character)}** ({c.character}), day {c.day}: {c.focus} "
            f"*({c.why})*"
            for c in resolution.session_candidates
        ]

    if resolution.system_log:
        out += ["", "## What the systems registered", ""]
        out += [f"- Day {r.day}, {r.system}: {r.reading}" for r in resolution.system_log]

    out += ["", "## What each character did", ""]
    for cid, turn in turns.items():
        out += [f"### {_name(universe, cid)}", "", f"*{turn.intent}*", ""]
        for n, a in enumerate(turn.actions, 1):
            line = f"{n}. Day {a.day}, {a.where}. {a.what}"
            if a.said_aloud:
                line += f" — «{_unquote(a.said_aloud)}»"
            out.append(line)
        if turn.sessions:
            out += ["", "Daily sessions:"]
            for ds in sorted(turn.sessions, key=lambda x: x.day):
                line = f"- Day {ds.day}: {ds.told or '(no session)'}"
                if ds.manner:
                    line += f" ({ds.manner})"
                if ds.kept_back:
                    line += f" *Kept back: {ds.kept_back}*"
                out.append(line)
        out += ["", f"> {turn.private}", ""]
    for cid, reason in failed.items():
        out += [f"### {_name(universe, cid)}", "", f"No answer: {reason}", ""]

    meta = {
        "round": spec.id,
        "arc": spec.arc,
        "days": [spec.start_day, spec.end_day],
        "trial": trial,
        "characters": spec.characters,
        "facts": list(fact_ids.values()) + [f for n in night for f in n.fact_ids.values()],
        "cost_usd": round(cost, 6),
    }
    path = universe.write_document(f"{folder}/{spec.id}.md", Document(meta, "\n".join(out)))
    raw = {
        "round": spec.id,
        "days": [spec.start_day, spec.end_day],
        "turns": {k: v.model_dump() for k, v in turns.items()},
        "failed": failed,
        "resolution": resolution.model_dump(),
        "fact_ids": fact_ids,
        "night": [
            {
                "agent": n.agent,
                "day": n.day,
                "turn": n.turn.model_dump(),
                "resolution": n.resolution.model_dump(),
                "fact_ids": n.fact_ids,
            }
            for n in night
        ],
    }
    path.with_suffix(".json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
    )
    return path


def write_arc(universe: Universe, outcome: ArcOutcome) -> Path:
    folder = arc_folder(outcome.arc, outcome.trial)
    out = [f"# Arc {outcome.arc}" + (" (trial)" if outcome.trial else ""), ""]
    for r in outcome.rounds:
        out += [
            f"## {r.spec.id} · days {r.spec.start_day}–{r.spec.end_day}",
            "",
            r.resolution.summary,
            "",
        ]
    if outcome.stopped:
        out += ["## Stopped", "", outcome.stopped, ""]
    meta = {
        "arc": outcome.arc,
        "trial": outcome.trial,
        "rounds": [r.spec.id for r in outcome.rounds],
        "cost_usd": round(outcome.cost_usd, 6),
        "stopped": outcome.stopped or None,
    }
    return universe.write_document(f"{folder}/arc.md", Document(meta, "\n".join(out)))
