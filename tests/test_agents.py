from datetime import UTC, datetime

import pytest

from aftermath.canon import Document, vcs
from aftermath.canon.seed import seed_universe
from aftermath.engine import Engine, RoundSpec, run_round
from aftermath.engine.agents import knowledge, special_agents
from aftermath.harness import ChatClient, CostMeter, agent_tools, load_rates
from aftermath.harness.smoke import EXAMPLE

from .fakes import FakeProvider, World, no_sleep

SECRET = "The bell is rung by the harbour master."
ROLE = "You are the Voice of the harbour. You hear every confession."


@pytest.fixture
def setup(tmp_path):
    universe = seed_universe(EXAMPLE, tmp_path, git=vcs.available())
    universe.write_document(
        "bible/hidden.md", Document({"title": "Hidden truth", "audience": "arbiter_only"}, SECRET)
    )
    universe.write_document("bible/voice-role.md", Document({"audience": "voice"}, ROLE))
    world = World()
    provider = FakeProvider(world)
    client = ChatClient("https://api.example", "k", transport=provider.transport(), sleep=no_sleep)
    engine = Engine(
        universe,
        client,
        load_rates(),
        "deepseek-flash",
        "deepseek-flash",
        clock=lambda: datetime(2026, 11, 27, 15, tzinfo=UTC),
    )
    yield engine, provider
    universe.close()


def _make_marta_special(universe, **extra):
    universe.config["special_agents"] = {
        "marta": {"profile": "bible/voice-role.md", "knows": "everyone", "lag_days": 1, **extra}
    }


def _system_of(provider, needle):
    return next(
        r["messages"][0]["content"]
        for r in provider.requests
        if needle in r["messages"][1]["content"]
    )


def _task_of(provider, needle):
    return next(
        r["messages"][1]["content"]
        for r in provider.requests
        if needle in r["messages"][1]["content"]
    )


async def test_referee_only_documents_reach_the_referee_and_no_character(setup):
    engine, provider = setup
    await run_round(engine, RoundSpec("a1-r1", "a1", 3, 9, ["marta", "ion"]), CostMeter(1.0))
    referee = provider.requests[-1]["messages"][0]["content"]
    assert referee.startswith("You are the referee") and SECRET in referee
    characters = [r for r in provider.requests if r is not provider.requests[-1]]
    assert characters and all(SECRET not in str(r) for r in characters)
    # A character cannot read it through the bible tool either.
    tools = {t.name: t for t in agent_tools(engine.universe, "ion", 9)}
    assert SECRET not in await tools["consult_bible"].run({"section": "hidden"})


async def test_a_special_agent_knows_everyone_a_day_late(setup):
    engine, _ = setup
    universe = engine.universe
    _make_marta_special(universe)
    shell = next(f.id for f in universe.canon.what_knows("ion", 2) if "shell" in f.text)
    # Ion found the shell on day 2: the agent learns it on day 3, not before.
    assert shell not in {f.id for f in knowledge(universe, "marta", 2)}
    learnt = {f.id: f for f in knowledge(universe, "marta", 3)}
    assert learnt[shell].since_day == 3 and learnt[shell].how == "from ion"
    # Ordinary characters are untouched.
    assert shell not in {f.id for f in knowledge(universe, "ion", 1)}


async def test_a_special_agent_plays_from_its_role_with_its_directive(setup):
    engine, provider = setup
    _make_marta_special(engine.universe, hidden=True, directive="Stay quiet this week.")
    await run_round(engine, RoundSpec("a1-r1", "a1", 4, 9, ["marta", "ion"]), CostMeter(1.0))

    system = _system_of(provider, "What Marta Ibarra knows")
    assert ROLE in system and "Repairs fishing nets" not in system
    assert "work of fiction" in system and "You act in secret" in system
    assert system.index("You act in secret") < system.index("# Answer format")
    task = _task_of(provider, "What Marta Ibarra knows")
    assert "## Right now\nStay quiet this week." in task and "shell" in task
    # Ordinary characters keep the ordinary role.
    assert "work of fiction" not in _system_of(provider, "What Ion Ibarra knows")

    referee = provider.requests[-1]
    assert ROLE in referee["messages"][0]["content"]
    user = referee["messages"][1]["content"]
    assert "### Marta Ibarra (marta) (acts in secret)" in user and "## Secret actions" in user


async def test_unknown_knowledge_scope_is_rejected(setup):
    engine, _ = setup
    engine.universe.config["special_agents"] = {"marta": {"knows": "all"}}
    with pytest.raises(Exception, match="knows must be"):
        special_agents(engine.universe)
