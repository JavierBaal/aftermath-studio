import json
from datetime import UTC, datetime

import pytest

from aftermath.canon import CanonError, Document, vcs
from aftermath.canon.seed import seed_universe
from aftermath.engine import Engine, run_session
from aftermath.harness import ChatClient, CostMeter, load_rates
from aftermath.harness.smoke import EXAMPLE

from .fakes import FakeProvider, no_sleep, reply

SECRET = "The bell is rung by the harbour master."
ROLE = "You are the Voice of the harbour. You hear every confession."


class Talk:
    """Plays a visitor who closes on their second line, a listener who asks, and a
    referee that records one fact."""

    def __init__(self):
        self.visitor_lines = 0
        self.listener_calls = 0
        self.referee_calls = 0

    def __call__(self, body):
        system = body["messages"][0]["content"]
        if system.startswith("You are the referee"):
            self.referee_calls += 1
            return reply(
                json.dumps(
                    {
                        "summary": "Ion talks about the shell.",
                        "facts": [
                            {
                                "key": "s1",
                                "text": "Ion tells the Voice he will throw the shell back.",
                                "how_visitor": "said it in his session",
                                "how_listener": "heard it in the session",
                            }
                        ],
                        "open_threads": ["Will Ion throw the shell back?"],
                    }
                )
            )
        if "private conversation with one person" in system:
            self.listener_calls += 1
            return reply(json.dumps({"says": "Have you heard it again?", "private": "Careful."}))
        self.visitor_lines += 1
        return reply(
            json.dumps(
                {
                    "says": f"Line {self.visitor_lines}.",
                    "close": self.visitor_lines == 2,
                    "private": "I am scared.",
                }
            )
        )


@pytest.fixture
def setup(tmp_path):
    universe = seed_universe(EXAMPLE, tmp_path, git=vcs.available())
    universe.write_document(
        "bible/hidden.md", Document({"title": "Hidden", "audience": "arbiter_only"}, SECRET)
    )
    universe.write_document("bible/voice-role.md", Document({"audience": "voice"}, ROLE))
    universe.config["special_agents"] = {
        "marta": {
            "profile": "bible/voice-role.md",
            "knows": "everyone",
            "directive": "Listen more than you speak.",
        }
    }
    universe.config["sessions"] = {
        "listener": "marta",
        "opening": ["Voice, are you there?", "Always. I'm listening."],
        "closing": ["Close the log.", "Log closed. Rest."],
        "max_exchanges": 5,
    }
    talk = Talk()
    provider = FakeProvider(talk)
    client = ChatClient("https://api.example", "k", transport=provider.transport(), sleep=no_sleep)
    engine = Engine(
        universe,
        client,
        load_rates(),
        "deepseek-flash",
        "deepseek-flash",
        clock=lambda: datetime(2026, 11, 27, 15, tzinfo=UTC),
    )
    yield engine, talk, provider
    universe.close()


async def test_a_session_is_a_dialogue_with_the_ritual_and_enters_the_canon(setup):
    engine, talk, provider = setup
    canon = engine.universe.canon
    out = await run_session(engine, "ion", 4, CostMeter(1.0), focus="The shell again.")

    assert (talk.visitor_lines, talk.listener_calls, talk.referee_calls) == (2, 1, 1)
    said = [(ln.speaker, ln.says) for ln in out.lines]
    assert said == [
        ("ion", "Voice, are you there?"),
        ("marta", "Always. I'm listening."),
        ("ion", "Line 1."),
        ("marta", "Have you heard it again?"),
        ("ion", "Line 2."),
        ("ion", "Close the log."),
        ("marta", "Log closed. Rest."),
    ]
    assert out.closed_by_visitor
    fid = out.fact_ids["s1"]
    assert {k.character for k in canon.who_knows(fid)} == {"ion", "marta"}
    assert [t.description for t in canon.threads()] == ["Will Ion throw the shell back?"]
    text = out.transcript.read_text(encoding="utf-8")
    assert "**Marta Ibarra:** Have you heard it again?" in text and fid in text

    visitor_task = provider.requests[2]["messages"][1]["content"]
    assert "## On your mind today\nThe shell again." in visitor_task
    assert "Ion Ibarra: Line 1." in visitor_task
    listener = provider.requests[1]["messages"]
    assert ROLE in listener[0]["content"] and "work of fiction" in listener[0]["content"]
    assert "## Right now\nListen more than you speak." in listener[1]["content"]
    referee = provider.requests[-1]["messages"]
    assert SECRET in referee[0]["content"] and "I am scared." in referee[1]["content"]
    assert all(SECRET not in str(r) for r in provider.requests[:-1])


async def test_a_trial_session_writes_only_the_transcript(setup):
    engine, _talk, _provider = setup
    canon = engine.universe.canon
    before = len(canon.facts())
    out = await run_session(engine, "ion", 4, CostMeter(1.0), trial=True)
    assert out.fact_ids == {} and len(canon.facts()) == before and not canon.threads()
    assert "_trials/sessions/d004-ion.md" in out.transcript.as_posix()


async def test_the_visitor_is_made_to_close_when_the_exchanges_run_out(setup):
    engine, talk, _provider = setup
    engine.universe.config["sessions"]["max_exchanges"] = 1
    out = await run_session(engine, "ion", 4, CostMeter(1.0), trial=True)
    assert talk.visitor_lines == 1 and talk.listener_calls == 0
    assert not out.closed_by_visitor


async def test_the_session_referee_has_its_own_small_limits(setup):
    engine, _talk, provider = setup
    engine.universe.config["sessions"]["max_facts"] = 2
    await run_session(engine, "ion", 4, CostMeter(1.0), trial=True)
    assert "At most 2 facts and 1 new threads" in provider.requests[-1]["messages"][0]["content"]
    engine.universe.config["sessions"]["max_threads"] = 0
    with pytest.raises(Exception, match="new threads; the limit is 0"):
        await run_session(engine, "ion", 4, CostMeter(1.0), trial=True)


async def test_sessions_need_a_special_agent_listener(setup):
    engine, _talk, _provider = setup
    engine.universe.config["sessions"]["listener"] = "ion"
    with pytest.raises(CanonError, match="special agent"):
        await run_session(engine, "marta", 4, CostMeter(1.0))
