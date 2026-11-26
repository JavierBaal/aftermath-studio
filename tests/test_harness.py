import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import BaseModel

from aftermath.canon import Document, create_universe
from aftermath.harness import (
    AgentFailed,
    CapReached,
    Caps,
    ChatClient,
    CostMeter,
    Prefix,
    ProviderError,
    RoundAborted,
    Usage,
    agent_tools,
    load_rates,
    output_instructions,
    parse_output,
    run_agent,
    run_batch,
)

from .fakes import FakeProvider, no_sleep, reply, tool_reply

OFF_PEAK = datetime(2026, 11, 26, 15, 0, tzinfo=UTC)  # Thursday afternoon
PEAK = datetime(2026, 11, 26, 7, 0, tzinfo=UTC)  # Thursday morning


class Turn(BaseModel):
    action: str
    reason: str


def client_for(provider: FakeProvider) -> ChatClient:
    return ChatClient(
        "https://api.example", "test-key", transport=provider.transport(), sleep=no_sleep
    )


PREFIX = Prefix(
    role_instructions="You are a character.\n\n" + output_instructions(Turn), core="A harbour town."
)


# ----------------------------------------------------------------------- pricing


def test_rates_peak_and_off_peak():
    rates = load_rates()
    usage = Usage(cache_hit=1_000_000, cache_miss=1_000_000, output=1_000_000)
    assert rates.cost("deepseek-flash", usage, PEAK) == pytest.approx(0.006 + 0.30 + 1.20)
    assert rates.cost("deepseek-flash", usage, OFF_PEAK) == pytest.approx((0.006 + 0.30 + 1.20) / 2)
    saturday_morning = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
    assert not rates.is_peak(saturday_morning)
    assert rates.is_peak(datetime(2026, 11, 26, 9, 59, tzinfo=UTC))
    assert not rates.is_peak(datetime(2026, 11, 26, 10, 0, tzinfo=UTC))


def test_rates_aliases_and_unknown_models():
    rates = load_rates()
    assert rates.for_model("deepseek-v4-flash") == rates.for_model("deepseek-flash")
    with pytest.raises(KeyError):
        rates.for_model("mystery-model")


def test_usage_from_other_providers():
    u = Usage.from_api(
        {
            "prompt_tokens": 120,
            "completion_tokens": 7,
            "prompt_tokens_details": {"cached_tokens": 100},
        }
    )
    assert (u.cache_hit, u.cache_miss, u.output) == (100, 20, 7)


# ------------------------------------------------------------------------ client


async def test_client_retries_transient_errors_then_succeeds():
    provider = FakeProvider(
        [httpx.Response(503, text="busy"), httpx.ConnectError("down"), reply("{}")]
    )
    async with client_for(provider) as client:
        resp = await client.complete("deepseek-flash", [{"role": "user", "content": "hi"}])
    assert resp.content == "{}"
    assert len(provider.requests) == 3


async def test_client_does_not_retry_auth_errors():
    provider = FakeProvider([httpx.Response(401, text="bad key")])
    async with client_for(provider) as client:
        with pytest.raises(ProviderError) as err:
            await client.complete("deepseek-flash", [])
    assert err.value.status == 401


async def test_client_needs_a_key():
    with pytest.raises(ProviderError):
        ChatClient("https://api.example", "")


async def test_balance():
    async with client_for(FakeProvider([])) as client:
        assert await client.balance() == {"USD": 10.0}


# ------------------------------------------------------------------------ prompt


def test_prefix_is_stable_and_variable_content_goes_last():
    a = Prefix("role", "core", "profile")
    assert a.fingerprint() == Prefix("role", "core", "profile").fingerprint()
    assert a.fingerprint() != Prefix("role", "core", "other profile").fingerprint()
    assert output_instructions(Turn) == output_instructions(Turn)


def test_parse_output_tolerates_fences_but_not_bad_shapes():
    assert parse_output('```json\n{"action": "a", "reason": "b"}\n```', Turn).action == "a"
    assert parse_output('Sure: {"action": "a", "reason": "b"} done', Turn).reason == "b"
    for bad in ("no json", '{"action": "a"}', '{"action": }'):
        with pytest.raises(ValueError):
            parse_output(bad, Turn)


# -------------------------------------------------------------------------- loop


async def run(provider, **kw):
    async with client_for(provider) as client:
        defaults = {
            "client": client,
            "rates": load_rates(),
            "model": "deepseek-flash",
            "prefix": PREFIX,
            "task": "Day 3. What do you do?",
            "output_model": Turn,
            "meter": CostMeter(1.0),
            "clock": lambda: OFF_PEAK,
        }
        defaults.update(kw)
        return await run_agent(**defaults)


async def test_agent_answers_directly():
    provider = FakeProvider(
        [reply('{"action": "mends the net", "reason": "storm coming"}', hit=900, miss=100)]
    )
    result = await run(provider)
    assert result.output.action == "mends the net"
    assert result.turns == 1
    assert result.usage.cache_hit == 900
    sent = provider.requests[0]["messages"]
    assert sent[0]["role"] == "system" and "A harbour town." in sent[0]["content"]
    assert sent[1] == {"role": "user", "content": "Day 3. What do you do?"}


async def test_agent_uses_tools_then_answers():
    from aftermath.harness import Tool

    seen = []
    echo = Tool(
        "whisper",
        "d",
        {"type": "object", "properties": {}},
        lambda a: seen.append(a) or "the bell rang",
    )
    provider = FakeProvider(
        [
            tool_reply(("whisper", {"x": 1}), ("nope", {})),
            reply('{"action": "listens", "reason": "the bell"}'),
        ]
    )
    result = await run(provider, tools=[echo])
    assert seen == [{"x": 1}]
    assert result.tool_calls == ["whisper", "nope"]
    second = provider.requests[1]["messages"]
    assert second[2]["tool_calls"][0]["function"]["name"] == "whisper"
    assert second[3] == {"role": "tool", "tool_call_id": "call_0", "content": "the bell rang"}
    assert "no tool called 'nope'" in second[4]["content"]
    # The tool list is identical in every call, so it stays inside the cached prefix.
    assert provider.requests[0]["tools"] == provider.requests[1]["tools"]


async def test_last_turn_forces_an_answer():
    from aftermath.harness import Tool

    t = Tool("look", "d", {"type": "object", "properties": {}}, lambda a: "nothing")
    provider = FakeProvider(
        [tool_reply(("look", {})), reply('{"action": "waits", "reason": "nothing to see"}')]
    )
    result = await run(provider, tools=[t], caps=Caps(max_turns=2))
    assert result.turns == 2
    assert "tool_choice" not in provider.requests[0]
    assert provider.requests[1]["tool_choice"] == "none"


async def test_one_validation_retry_with_the_error_shown():
    provider = FakeProvider(
        [reply('{"action": "runs"}'), reply('{"action": "runs", "reason": "fear"}')]
    )
    result = await run(provider)
    assert result.validation_retries == 1
    feedback = provider.requests[1]["messages"][-1]["content"]
    assert "reason" in feedback and "only the corrected JSON" in feedback


async def test_second_bad_answer_fails_the_agent():
    provider = FakeProvider([reply("blah"), reply("still blah")])
    with pytest.raises(AgentFailed):
        await run(provider, actor="marta")


async def test_truncated_answer_counts_as_unreadable():
    provider = FakeProvider(
        [reply('{"action": "ru', finish="length"), reply('{"action": "r", "reason": "s"}')]
    )
    result = await run(provider)
    assert result.validation_retries == 1
    assert "cut off" in provider.requests[1]["messages"][-1]["content"]


async def test_cost_cap_stops_before_the_next_call():
    provider = FakeProvider(lambda body: tool_reply(("x", {}), miss=2_000_000))
    meter = CostMeter(0.10)
    from aftermath.harness import Tool

    with pytest.raises(CapReached):
        await run(provider, meter=meter, tools=[Tool("x", "d", {"type": "object"}, lambda a: "")])
    assert len(provider.requests) == 1  # 2M miss tokens off-peak = $0.30, over the cap
    assert meter.spent == pytest.approx(0.30 + 20 * 1.20 / 1e6 / 2)


async def test_calls_are_logged_with_cost(tmp_path):
    universe = create_universe(tmp_path, "u", "U", "es", git=False)
    provider = FakeProvider([reply('{"action": "a", "reason": "b"}', hit=1_000_000, miss=0, out=0)])
    await run(provider, canon=universe.canon, actor="marta", operation="trial-1")
    [event] = universe.canon.events("agent_call")
    assert event["actor"] == "marta"
    assert event["data"]["operation"] == "trial-1"
    assert event["data"]["prefix"] == PREFIX.fingerprint()
    assert event["cache_hit_tokens"] == 1_000_000
    assert event["cost_usd"] == pytest.approx(0.003)
    universe.close()


# ------------------------------------------------------------------------- batch


async def test_batch_gives_a_second_chance():
    attempts = {"marta": 0, "ion": 0}

    def job(name, fail_times):
        async def go():
            attempts[name] += 1
            if attempts[name] <= fail_times:
                raise AgentFailed("bad answer")
            return name.upper()

        return go

    out = await run_batch({"marta": job("marta", 1), "ion": job("ion", 0)})
    assert out.results == {"marta": "MARTA", "ion": "ION"}
    assert out.failed == {}


async def test_batch_aborts_when_more_than_half_fail():
    async def bad():
        raise AgentFailed("no")

    async def good():
        return 1

    out = await run_batch({"a": bad, "b": good, "c": good})
    assert out.failed == {"a": "no"}
    with pytest.raises(RoundAborted):
        await run_batch({"a": bad, "b": bad, "c": good})


async def test_batch_respects_concurrency_and_stops_on_cap():
    running, peak = 0, 0

    async def slow():
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return True

    await run_batch({str(i): slow for i in range(6)}, max_concurrency=2)
    assert peak == 2

    async def over():
        raise CapReached("cap")

    with pytest.raises(CapReached):
        await run_batch({"a": over, "b": slow})


# ------------------------------------------------------------------- agent tools


@pytest.fixture
def town(tmp_path):
    u = create_universe(tmp_path, "town", "Town", "es", git=False)
    c = u.canon
    for cid, name, arrival in (("marta", "Marta", 0), ("ion", "Ion", 0), ("rosa", "Rosa", 30)):
        c.add_character(cid, name, f"characters/{cid}.md", arrival_day=arrival)
        u.write_document(
            f"characters/{cid}.md", Document({"id": cid}, f"{name}'s secret: hidden.\n")
        )
    c.relate("marta", "ion", "siblings", day=0, tension="old debt")
    known = c.add_fact("The lighthouse went dark.", day=10, origin="simulation")
    c.add_fact("Ion burned the letter.", day=12, origin="simulation")
    c.grant_knowledge("marta", known.id, since_day=10, how="saw it")
    u.write_document("bible/history.md", Document({}, "Founded by smugglers.\n"))
    u.write_document("bible/places/pier.md", Document({}, "A long wooden pier.\n"))
    yield u
    u.close()


async def call(tools, name, args=None):
    return await {t.name: t for t in tools}[name].run(args or {})


async def test_agent_tools_respect_what_the_character_can_know(town):
    early = agent_tools(town, "marta", 5)
    later = agent_tools(town, "marta", 20)
    assert "nothing yet" in await call(early, "what_i_know")
    assert "lighthouse" in await call(later, "what_i_know")
    assert "burned" not in await call(later, "what_i_know")
    assert "Ion (ion): siblings; tension: old debt" in await call(later, "relationships")


def test_round_agents_only_get_tools_for_what_their_task_lacks(town):
    names = lambda tools: [t.name for t in tools]
    assert names(agent_tools(town, "marta", 20)) == [
        "what_i_know",
        "relationships",
        "character_profile",
        "consult_bible",
    ]
    slim = agent_tools(town, "marta", 20, knowledge_in_task=True)
    assert names(slim) == ["character_profile", "consult_bible"]
    cut = agent_tools(town, "marta", 20, knowledge_in_task=True, facts_cut=True)
    assert names(cut) == ["what_i_know", "character_profile", "consult_bible"]


async def test_agent_tools_hide_other_profiles_and_future_arrivals(town):
    tools = agent_tools(town, "marta", 20)
    assert "Marta's secret" in await call(tools, "character_profile", {"id": "marta"})
    other = await call(tools, "character_profile", {"id": "ion"})
    assert "secret" not in other and "siblings" in other
    assert "no character" in await call(tools, "character_profile", {"id": "rosa"})
    assert "Rosa" in await call(agent_tools(town, "marta", 40), "character_profile", {"id": "rosa"})


async def test_consult_bible(town):
    tools = agent_tools(town, "ion", 0)
    assert await call(tools, "consult_bible") == "Sections: history, places/pier"
    assert "smugglers" in await call(tools, "consult_bible", {"section": "history"})
    assert "pier" in await call(tools, "consult_bible", {"section": "places/pier"})
    assert "No section" in await call(tools, "consult_bible", {"section": "../../canon"})


# ------------------------------------------------------------------ seed and smoke


def test_example_seed_loads(tmp_path):
    from aftermath.canon.seed import seed_universe
    from aftermath.harness.smoke import EXAMPLE

    u = seed_universe(EXAMPLE, tmp_path, git=False)
    assert [c.id for c in u.canon.characters()] == ["ion", "marta"]
    assert len(u.canon.what_knows("ion", 2)) == 2
    assert len(u.canon.what_knows("marta", 2)) == 1
    assert u.core_words() < 3000
    u.close()


async def test_smoke_runs_end_to_end_against_a_fake(monkeypatch, capsys):
    from aftermath.harness import smoke

    monkeypatch.setenv("AGENTS_API_KEY", "test-key")
    monkeypatch.setenv("AGENTS_MODEL", "deepseek-flash")
    answer = (
        '{"action": "mends", "reason": "habit", "said_aloud": null, "near_the_water_at_317": false}'
    )
    script = [
        tool_reply(("what_i_know", {})),
        reply(answer),
        reply(answer, hit=800),
        reply(answer, hit=1500),
    ]
    provider = FakeProvider(script)
    code = await smoke.main([], transport=provider.transport())
    out = capsys.readouterr().out
    assert code == 0, out
    assert out.count("does:  mends") == 3
    assert "Balance USD" in out


async def test_repeated_tool_calls_are_not_run_twice():
    from aftermath.harness import Tool

    runs = []
    t = Tool(
        "look", "d", {"type": "object", "properties": {}}, lambda a: runs.append(a) or "the sea"
    )
    provider = FakeProvider(
        [
            tool_reply(("look", {"at": "pier"})),
            tool_reply(("look", '{ "at" : "pier" }'), ("look", {"at": "bar"})),
            reply('{"action": "a", "reason": "b"}'),
        ]
    )
    await run(provider, tools=[t])
    assert runs == [{"at": "pier"}, {"at": "bar"}]
    assert "already called look" in provider.requests[2]["messages"][-2]["content"]


async def test_semantic_validation_feeds_the_retry():
    provider = FakeProvider(
        [reply('{"action": "flies", "reason": "b"}'), reply('{"action": "walks", "reason": "b"}')]
    )

    def no_flying(t):
        return ["nobody can fly in this world"] if t.action == "flies" else []

    result = await run(provider, validate=no_flying)
    assert result.output.action == "walks"
    assert "nobody can fly" in provider.requests[1]["messages"][-1]["content"]
