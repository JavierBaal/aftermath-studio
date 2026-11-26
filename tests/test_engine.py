import json
import re
from datetime import UTC, datetime

import pytest

from aftermath.canon import vcs
from aftermath.canon.seed import seed_universe
from aftermath.engine import Engine, RoundSpec, run_arc, run_round
from aftermath.harness import ChatClient, CostMeter, load_rates
from aftermath.harness.smoke import EXAMPLE

from .fakes import FakeProvider, no_sleep, reply

ROUND = re.compile(r"# Round (\S+): days (\d+) to (\d+)")
ACTION = re.compile(r"\[(\w+/\d+)\] day (\d+)")
WHO = re.compile(r"## What (.+?) knows")


def character_answer(user: str, **overrides) -> str:
    _, start, _ = ROUND.search(user).groups()
    name = WHO.search(user).group(1)
    turn = {
        "intent": f"{name} wants a quiet week.",
        "actions": [
            {"day": int(start), "where": "the harbour", "what": f"{name} walks along the harbour."}
        ],
        "private": "I am tired.",
    }
    turn.update(overrides)
    return json.dumps(turn)


def referee_answer(user: str, *, skip_last: bool = False) -> str:
    actions = ACTION.findall(user.split("## What the characters did")[1])
    if skip_last:
        actions = actions[:-1]
    facts = [
        {
            "key": f"n{i}",
            "text": f"Action {aid} happened.",
            "day": int(day),
            "from_actions": [aid],
            "known_by": [{"character": aid.split("/")[0], "since_day": int(day), "how": "did it"}],
        }
        for i, (aid, day) in enumerate(actions, 1)
    ]
    return json.dumps(
        {"summary": "A quiet week.", "facts": facts, "open_threads": ["Who rings the bell?"]}
    )


class World:
    """Fake provider that plays every character and the referee."""

    def __init__(self):
        self.referee_calls = 0
        self.character_calls = 0
        self.referee_mode = "ok"  # ok | skip_once | always_bad
        self.character_override = None

    def __call__(self, body):
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if system.startswith("You are the referee"):
            self.referee_calls += 1
            if self.referee_mode == "always_bad":
                return reply("not json")
            skip = self.referee_mode == "skip_once" and self.referee_calls == 1
            return reply(referee_answer(user, skip_last=skip), hit=500, miss=500)
        self.character_calls += 1
        if self.character_override and self.character_calls == 1:
            return reply(json.dumps(self.character_override))
        return reply(character_answer(user), hit=400, miss=200)


@pytest.fixture
def setup(tmp_path):
    universe = seed_universe(EXAMPLE, tmp_path, git=vcs.available())
    world = World()
    provider = FakeProvider(world)
    client = ChatClient("https://api.example", "k", transport=provider.transport(), sleep=no_sleep)
    engine = Engine(
        universe,
        client,
        load_rates(),
        "deepseek-flash",
        "deepseek-flash",
        clock=lambda: datetime(2026, 11, 26, 15, tzinfo=UTC),
    )
    yield engine, world, provider
    universe.close()


async def test_a_round_writes_facts_knowledge_threads_and_a_report(setup):
    engine, _world, provider = setup
    canon = engine.universe.canon
    spec = RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"])
    out = await run_round(engine, spec, CostMeter(1.0))

    assert set(out.turns) == {"marta", "ion"}
    assert len(out.fact_ids) == 2
    new = [canon.get_fact(i) for i in out.fact_ids.values()]
    assert all(f.origin == "simulation" and f.source == "a1-r1" for f in new)
    assert [f.id for f in canon.what_knows("marta", 9)][-1] in out.fact_ids.values()
    assert [t.description for t in canon.threads()] == ["Who rings the bell?"]
    assert [r.id for r in canon.rounds()] == ["a1-r1"]
    report = out.report.read_text(encoding="utf-8")
    assert "A quiet week." in report and "> I am tired." in report
    assert json.loads(out.report.with_suffix(".json").read_text(encoding="utf-8"))["fact_ids"]
    assert out.cost_usd > 0
    # Characters share role and core; each one's task carries only what they know.
    marta_task = next(
        r["messages"][1]["content"]
        for r in provider.requests
        if "What Marta Ibarra knows" in r["messages"][1]["content"]
    )
    assert "cannery" in marta_task and "instead" not in marta_task


async def test_referee_must_account_for_every_action(setup):
    engine, world, provider = setup
    world.referee_mode = "skip_once"
    out = await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    assert world.referee_calls == 2
    feedback = provider.requests[-1]["messages"][-1]["content"]
    assert "neither used nor discarded" in feedback
    assert len(out.fact_ids) == 2


async def test_characters_cannot_pass_on_facts_they_do_not_know(setup):
    engine, world, provider = setup
    world.character_override = {
        "intent": "x",
        "actions": [
            {
                "day": 3,
                "where": "pier",
                "what": "talks",
                "tells": [{"fact_id": "F0099", "to": ["ion"]}],
            }
        ],
        "private": "y",
    }
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta"]), CostMeter(1.0))
    assert "do not know a fact 'F0099'" in provider.requests[1]["messages"][-1]["content"]


async def test_an_arc_chains_rounds_and_commits(setup):
    engine, _world, _ = setup
    canon = engine.universe.canon
    out = await run_arc(engine, "a1", 3, rounds=2, days_per_round=7)
    assert not out.stopped
    assert [r.spec.id for r in out.rounds] == ["a1-r1", "a1-r2"]
    assert [(r.start_day, r.end_day) for r in canon.rounds("a1")] == [(3, 9), (10, 16)]
    assert canon.get_arc("a1").status == "done"
    # Round 2's characters already know what they did in round 1.
    r1_fact = out.rounds[0].fact_ids["n1"]
    assert r1_fact in {f.id for f in canon.what_knows("marta", 9)} | {
        f.id for f in canon.what_knows("ion", 9)
    }
    assert (engine.universe.root / "arcs/a1/arc.md").exists()
    with pytest.raises(ValueError):
        await run_arc(engine, "a2", 5, rounds=1)
    if vcs.available():
        log = vcs._git(engine.universe.root, "log", "--oneline").stdout
        assert "Simulate arc a1" in log


async def test_a_trial_leaves_the_canon_untouched(setup):
    engine, _world, _ = setup
    canon = engine.universe.canon
    before = (len(canon.facts()), len(canon.threads()), canon.rounds())
    out = await run_arc(engine, "t1", 3, rounds=2, trial=True)
    assert len(out.rounds) == 2
    assert (len(canon.facts()), len(canon.threads()), canon.rounds()) == before
    assert canon.arcs() == []
    assert (engine.universe.root / "arcs/_trials/t1/t1-r2.md").exists()
    assert canon.total_cost() > 0  # costs are still recorded


async def test_a_failing_referee_stops_the_arc_without_partial_writes(setup):
    engine, world, _ = setup
    world.referee_mode = "always_bad"
    canon = engine.universe.canon
    facts_before = len(canon.facts())
    out = await run_arc(engine, "a1", 3, rounds=2)
    assert out.rounds == []
    assert "referee" in out.stopped
    assert len(canon.facts()) == facts_before
    assert canon.get_arc("a1").status == "running"
    assert canon.events("round_failed")


async def test_engine_smoke_against_a_fake(monkeypatch, capsys, tmp_path):
    from aftermath.engine import smoke

    monkeypatch.setenv("AGENTS_API_KEY", "k")
    monkeypatch.setenv("AFTERMATH_UNIVERSES_DIR", str(tmp_path))
    provider = FakeProvider(World())
    code = await smoke.main(
        ["--rounds", "2", "--language", "es", "--keep"], transport=provider.transport()
    )
    out = capsys.readouterr().out
    assert code == 0, out
    assert "=== a1-r2" in out and "language: es" in out
    assert any("Spanish (Spain)" in r["messages"][0]["content"] for r in provider.requests)
    assert (tmp_path / "salt-harbour" / "arcs" / "a1" / "a1-r2.md").exists()


async def test_public_descriptions_reach_the_referee_and_the_other_characters(setup):
    engine, _world, provider = setup
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    marta_task = next(
        r["messages"][1]["content"]
        for r in provider.requests
        if "What Marta Ibarra knows" in r["messages"][1]["content"]
    )
    assert "Owns and runs the harbour bar" in marta_task
    assert "Repairs fishing nets" not in marta_task  # her own sheet is in her prefix
    referee = provider.requests[-1]["messages"][1]["content"]
    assert "Owns and runs the harbour bar" in referee and "Repairs fishing nets" in referee
    assert "secret" not in referee.lower()


def _resolution(user, **extra):
    data = json.loads(referee_answer(user))
    data.update(extra)
    return reply(json.dumps(data))


async def test_an_action_cannot_be_used_and_discarded(setup):
    engine, _world, provider = setup
    answers = []

    def script(body):
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if not system.startswith("You are the referee"):
            return reply(character_answer(user))
        answers.append(1)
        if len(answers) == 1:
            return _resolution(
                user, discarded=[{"action_id": "marta/1", "reason": "she already knew"}]
            )
        return _resolution(user)

    provider.script = script
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    assert (
        "both used in a fact and discarded: marta/1"
        in provider.requests[-1]["messages"][-1]["content"]
    )


async def test_threads_are_closed_and_capped(setup):
    engine, _world, provider = setup
    canon = engine.universe.canon
    old = canon.open_thread("Will Ion pay?", day=2)
    calls = []

    def script(body):
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if not system.startswith("You are the referee"):
            return reply(character_answer(user))
        calls.append(1)
        assert f"[{old.id}] Will Ion pay?" in user
        if len(calls) == 1:
            return _resolution(user, open_threads=["a", "b", "c", "d"])
        return _resolution(
            user, open_threads=["a"], closed_threads=[{"thread_id": old.id, "how": "He paid half."}]
        )

    provider.script = script
    out = await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    assert "4 new threads; the limit is 3" in provider.requests[-1]["messages"][-1]["content"]
    closed = canon.threads(status="closed")
    assert [(t.id, t.closed_day) for t in closed] == [(old.id, 9)]
    assert "He paid half." in closed[0].closed_in
    assert "**Closed threads**" in out.report.read_text(encoding="utf-8")


def test_report_does_not_double_quotes():
    from aftermath.engine.report import _unquote

    assert _unquote("««Ya está puesto, mujer.»»") == "Ya está puesto, mujer."
    assert _unquote('"Nada."') == "Nada."
    assert _unquote("Nada.") == "Nada."
