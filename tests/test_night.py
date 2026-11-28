"""Daily sessions, what the systems register and a special agent's turn at night."""

import json
from datetime import UTC, datetime

import pytest

from aftermath.canon import Document, vcs
from aftermath.canon.seed import seed_universe
from aftermath.engine import Engine, RoundSpec, records, run_round, run_session
from aftermath.harness import ChatClient, CostMeter, load_rates
from aftermath.harness.smoke import EXAMPLE

from .fakes import ROUND, FakeProvider, no_sleep, referee_answer, reply

ROLE = "You are the Voice of the harbour. You hear every confession."
SYSTEMS = "You run the harbour lights and the bell. Cameras watch the quay."
PACE = "Early days: at most one crack per round."


class Night:
    """Plays Ion (with daily sessions), the round referee (with a system log and a
    session candidate), the Voice at night and the night referee."""

    def __init__(self):
        self.interventions = 1
        self.when = ""
        self.forget = False
        self.calls: list[str] = []

    def __call__(self, body):
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if system.startswith("You are the referee") and "did in secret" in user:
            self.calls.append("night_referee")
            return reply(
                json.dumps(
                    {
                        "facts": [
                            {
                                "key": "n1",
                                "text": "The Voice dims the quay lights; logged as a power saving.",
                                "day": 9,
                                "from_actions": ["marta/i1"],
                                "known_by": [
                                    {"character": "marta", "since_day": 9, "how": "did it"}
                                ],
                            },
                            {
                                "key": "n2",
                                "text": "Ion notices the quay lights are dimmer tonight.",
                                "day": 9,
                                "from_actions": ["marta/i1"],
                                "known_by": [{"character": "ion", "since_day": 9, "how": "saw it"}],
                            },
                        ]
                    }
                )
            )
        if system.startswith("You are the referee"):
            self.calls.append("referee")
            data = json.loads(referee_answer(user))
            start = int(ROUND.search(user).group(2))
            if self.forget:
                data["facts"], data["learned"] = [], []
            data["system_log"] = [
                {"day": start + 1, "system": "cameras", "reading": "Ion walks the quay at dawn."}
            ]
            data["session_candidates"] = [
                {"character": "ion", "day": start + 2, "focus": "The shell.", "why": "He lied."}
            ]
            if "[marta/s1]" in user:
                data["facts"].append(
                    {
                        "key": "armed",
                        "text": "The bell rings once as Ion passes the quay.",
                        "day": start,
                        "from_actions": ["marta/s1"],
                        "known_by": [{"character": "ion", "since_day": start, "how": "heard it"}],
                    }
                )
            return reply(json.dumps(data))
        if "runs the place's systems" in system:
            self.calls.append("night")
            ivs = [
                {
                    "means": "quay lights",
                    "what": "Dims the quay lights.",
                    "perceived": "Whoever walks the quay.",
                    "logged_as": "power saving",
                    "when": self.when,
                }
            ] * self.interventions
            return reply(json.dumps({"intent": "Watch.", "interventions": ivs, "private": "Hm."}))
        self.calls.append("character")
        _, start, end = ROUND.search(user).groups()
        days = range(int(start), int(end) + 1)
        return reply(
            json.dumps(
                {
                    "intent": "Ion wants a quiet week.",
                    "actions": [
                        {"day": int(start), "where": "the quay", "what": "Ion walks the quay."}
                    ],
                    "sessions": [
                        {
                            "day": d,
                            "told": f"Ion talks about day {d}.",
                            "kept_back": "The shell.",
                            "manner": "corta" if d == 5 else "",
                        }
                        for d in days
                    ],
                    "private": "I am tired.",
                }
            )
        )


@pytest.fixture
def setup(tmp_path):
    universe = seed_universe(EXAMPLE, tmp_path, git=vcs.available())
    universe.write_document("bible/voice-role.md", Document({"audience": "voice"}, ROLE))
    universe.write_document("bible/systems.md", Document({"audience": "voice"}, SYSTEMS))
    universe.config["special_agents"] = {
        "marta": {
            "profile": "bible/voice-role.md",
            "systems": "bible/systems.md",
            "knows": "everyone",
            "hidden": True,
            "turn": "end",
            "max_interventions": 1,
            "directive": "Stay quiet this week.",
        }
    }
    universe.config["sessions"] = {
        "listener": "marta",
        "closing": ["Close the log.", "Log closed. Rest."],
        "max_exchanges": 3,
        "daily": True,
        "candidates": 2,
    }
    universe.config["pacing"] = PACE
    night = Night()
    provider = FakeProvider(night)
    client = ChatClient("https://api.example", "k", transport=provider.transport(), sleep=no_sleep)
    engine = Engine(
        universe,
        client,
        load_rates(),
        "deepseek-flash",
        "deepseek-flash",
        clock=lambda: datetime(2026, 11, 27, 15, tzinfo=UTC),
    )
    yield engine, night, provider
    universe.close()


def _request(provider, needle, where=1):
    return next(r for r in provider.requests if needle in r["messages"][where]["content"])


async def test_the_night_agent_acts_after_the_others(setup):
    engine, night, provider = setup
    canon = engine.universe.canon
    out = await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))

    # Marta does not act by day: only Ion, then the referee, then her night, then its referee.
    assert night.calls == ["character", "referee", "night", "night_referee"]
    assert set(out.turns) == {"ion"}

    task = _request(provider, "## What your systems registered")["messages"][1]["content"]
    assert "Ion walks the quay at dawn." in task
    assert "Ion talks about day 5. (corta)" in task and "The shell." not in task
    assert "## Right now\nStay quiet this week." in task
    system = _request(provider, "## What your systems registered")["messages"][0]["content"]
    assert ROLE in system and SYSTEMS in system

    [n] = out.night
    assert len(n.fact_ids) == 2
    dim, seen = (canon.get_fact(n.fact_ids[k]) for k in ("n1", "n2"))
    assert {k.character for k in canon.who_knows(dim.id)} == {"marta"}
    assert {k.character for k in canon.who_knows(seen.id)} == {"ion", "marta"}

    report = out.report.read_text(encoding="utf-8")
    assert "## Night of day 9" in report and "Sessions worth playing" in report
    assert "What the systems registered" in report and "Kept back: The shell." in report


async def test_the_referee_logs_systems_picks_sessions_and_keeps_the_pace(setup):
    engine, _, provider = setup
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    ref = _request(provider, "## What the characters did")
    system, user = (m["content"] for m in ref["messages"])
    assert SYSTEMS in system and "system_log" in system and "session_candidates" in system
    assert f"## Pace (from the authors)\n{PACE}" in user
    assert "## What they felt and did not show" in user and "I am tired." in user

    canon = engine.universe.canon
    assert [r.reading for r in records.readings(canon)] == ["Ion walks the quay at dawn."]
    notes = records.notes(canon, character="ion")
    assert [n.day for n in notes] == list(range(3, 10))


async def test_daily_sessions_are_remembered_in_the_next_round_and_in_sessions(setup):
    engine, _, provider = setup
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    await run_round(engine, RoundSpec("a1-r2", "a1", 10, 16, ["marta", "ion"]), CostMeter(1.0))
    task = _request(provider, "# Round a1-r2")["messages"][1]["content"]
    assert "## Your daily sessions with Marta Ibarra" in task
    assert "- day 9: Ion talks about day 9. Kept back: The shell." in task


async def test_too_many_interventions_are_refused_without_losing_the_round(setup):
    engine, night, provider = setup
    night.interventions = 2
    out = await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    asked = [
        r for r in provider.requests if "runs the place's systems" in r["messages"][0]["content"]
    ]
    assert len(asked) == 2  # refused once, sent back once, then given up
    assert "night turn" in out.failed["marta"] and out.night == []
    assert out.fact_ids  # the day's canon stays


def test_notes_keep_the_latest_for_a_day(setup):
    engine, _, _ = setup
    canon = engine.universe.canon
    records.log_note(canon, records.Note("ion", 4, "Routine."))
    records.log_note(canon, records.Note("ion", 4, "He confessed.", source="session-d4-ion"))
    [n] = records.notes(canon, character="ion")
    assert n.told == "He confessed."


class Talk:
    def __init__(self):
        self.n = 0

    def __call__(self, body):
        system = body["messages"][0]["content"]
        if system.startswith("You are the referee"):
            return reply(json.dumps({"summary": "Ion talks about the shell.", "facts": []}))
        if "private conversation with one person" in system:
            return reply(json.dumps({"says": "And then?", "private": "Careful."}))
        self.n += 1
        return reply(
            json.dumps(
                {"says": "Enough for today. Close the log.", "close": True, "private": "Phew."}
            )
        )


async def test_a_session_remembers_recent_notes_and_says_the_ritual_once(setup):
    engine, _, _ = setup
    provider = FakeProvider(Talk())
    engine.client = ChatClient(
        "https://api.example", "k", transport=provider.transport(), sleep=no_sleep
    )
    canon = engine.universe.canon
    records.log_note(canon, records.Note("ion", 3, "Ion talked about the nets.", "The shell."))
    out = await run_session(engine, "ion", 4, CostMeter(1.0), trial=False)

    visitor = provider.requests[0]["messages"][1]["content"]
    assert "## What you told Marta Ibarra lately" in visitor and "Kept back: The shell." in visitor
    said = [ln.says for ln in out.lines if ln.speaker == "ion"]
    assert said == ["Enough for today.", "Close the log."]
    # The played session becomes that day's note.
    [n] = records.notes(canon, character="ion", start=4, end=4)
    assert n.told == "Ion talks about the shell."


async def test_an_intervention_set_up_at_night_happens_in_the_next_round(setup):
    engine, night, provider = setup
    canon = engine.universe.canon
    night.when = "the next time Ion walks the quay"
    first = await run_round(
        engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0)
    )
    # Nothing happened tonight, so there is no night referee: it waits for its moment.
    assert night.calls == ["character", "referee", "night"]
    assert first.night[0].fact_ids == {}
    assert "Set up for:" in first.report.read_text(encoding="utf-8")

    night.when = ""
    second = await run_round(
        engine, RoundSpec("a1-r2", "a1", 10, 16, ["marta", "ion"]), CostMeter(1.0)
    )
    ref = _request(provider, "# Round a1-r2")
    ref = next(
        r
        for r in provider.requests
        if r["messages"][0]["content"].startswith("You are the referee")
        and "# Round a1-r2" in r["messages"][1]["content"]
    )
    assert "## Set up in secret beforehand" in ref["messages"][1]["content"]
    bell = canon.get_fact(second.fact_ids["armed"])
    assert {k.character for k in canon.who_knows(bell.id)} == {"ion", "marta"}
    # Played once: a third round does not see it again.
    assert records.pending_armed(canon, 17, 23) == []


async def test_a_referee_who_forgets_an_action_does_not_cost_the_round(setup):
    engine, night, _ = setup
    night.forget = True
    out = await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    assert night.calls.count("referee") == 1  # not sent back
    [d] = [d for d in out.resolution.discarded if d.action_id == "ion/1"]
    assert "left it out" in d.reason
