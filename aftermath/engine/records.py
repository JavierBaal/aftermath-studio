"""What happens every day without being a story: the daily sessions and what the
systems register.

Neither is canon. A universe with daily sessions (``sessions.daily: true``) has every
character write one line a day about their session with the listener; a special agent
with a ``systems`` document has the referee log what its sensors registered. Both are
kept as events in the canon the round runs on (a scratch copy in a trial), so the
listener can read them that night and remember them in later sessions.
"""

from __future__ import annotations

from dataclasses import dataclass

from aftermath.canon import Canon

from .models import DailySession, Intervention, SystemReading

NOTE = "session_note"
READING = "system_reading"
ARMED = "armed_intervention"
SPENT = "armed_spent"


@dataclass(frozen=True)
class Note:
    character: str
    day: int
    told: str
    kept_back: str = ""
    manner: str = ""
    source: str = ""


def log_notes(canon: Canon, character: str, sessions: list[DailySession], source: str) -> None:
    for s in sessions:
        log_note(
            canon,
            Note(character, s.day, s.told.strip(), s.kept_back.strip(), s.manner.strip(), source),
        )


def log_note(canon: Canon, note: Note) -> None:
    canon.log_event(
        NOTE,
        note.character,
        {
            "day": note.day,
            "told": note.told,
            "kept_back": note.kept_back,
            "manner": note.manner,
            "source": note.source,
        },
    )


def notes(
    canon: Canon, *, character: str | None = None, start: int = 0, end: int | None = None
) -> list[Note]:
    """Notes between ``start`` and ``end`` (inclusive). A later note for the same
    character and day (a session that was played out) replaces the earlier one."""
    out: dict[tuple[str, int], Note] = {}
    for e in canon.events(NOTE):
        d = e["data"]
        day = int(d.get("day", -1))
        if character and e["actor"] != character:
            continue
        if day < start or (end is not None and day > end):
            continue
        out[(e["actor"], day)] = Note(
            e["actor"],
            day,
            d.get("told", ""),
            d.get("kept_back", ""),
            d.get("manner", ""),
            d.get("source", ""),
        )
    return sorted(out.values(), key=lambda n: (n.day, n.character))


def log_readings(canon: Canon, agent: str, readings: list[SystemReading], source: str) -> None:
    for r in readings:
        canon.log_event(
            READING,
            agent,
            {"day": r.day, "system": r.system, "reading": r.reading, "source": source},
        )


def readings(canon: Canon, *, start: int = 0, end: int | None = None) -> list[SystemReading]:
    out = []
    for e in canon.events(READING):
        d = e["data"]
        day = int(d.get("day", -1))
        if day < start or (end is not None and day > end):
            continue
        out.append(SystemReading(day=day, system=d.get("system", ""), reading=d.get("reading", "")))
    return sorted(out, key=lambda r: r.day)


def note_line(note: Note, *, with_kept_back: bool) -> str:
    if not note.told and not note.manner:
        return f"- day {note.day}: (no session)"
    line = f"- day {note.day}: {note.told or '(nothing)'}"
    if note.manner:
        line += f" ({note.manner})"
    if with_kept_back and note.kept_back:
        line += f" Kept back: {note.kept_back}"
    return line


@dataclass(frozen=True)
class Armed:
    """An intervention a special agent set up at night for the coming days."""

    key: str
    agent: str
    first_day: int
    last_day: int
    intervention: Intervention


def log_armed(canon: Canon, armed: Armed) -> None:
    canon.log_event(
        ARMED,
        armed.agent,
        {
            "key": armed.key,
            "first_day": armed.first_day,
            "last_day": armed.last_day,
            "intervention": armed.intervention.model_dump(),
        },
    )


def pending_armed(canon: Canon, start: int, end: int) -> list[Armed]:
    """Armed interventions that could happen between ``start`` and ``end`` and have not
    been played in a round yet."""
    spent = {e["data"].get("key") for e in canon.events(SPENT)}
    out = []
    for e in canon.events(ARMED):
        d = e["data"]
        if d.get("key") in spent:
            continue
        first, last = int(d.get("first_day", 0)), int(d.get("last_day", 0))
        if last < start or first > end:
            continue
        out.append(
            Armed(d["key"], e["actor"], first, last, Intervention(**d.get("intervention", {})))
        )
    return out


def spend_armed(canon: Canon, armed: list[Armed], round_id: str) -> None:
    for a in armed:
        canon.log_event(SPENT, a.agent, {"key": a.key, "round": round_id})
