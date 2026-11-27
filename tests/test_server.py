"""The MCP server: tools wired through a real MCP client, and Studio's logic directly."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp.client import Client

from aftermath.canon import vcs
from aftermath.harness import Settings
from aftermath.server import Studio, StudioError, build_server
from aftermath.server.app import server_settings

from .fakes import FakeProvider, World, no_sleep

TOOLS = {
    "open_session",
    "close_session",
    "record_disagreement",
    "create_universe",
    "read_document",
    "write_document",
    "create_character",
    "relate",
    "run_trial",
    "run_arc",
    "run_session",
    "task_status",
    "round_summary",
}


def settings(tmp_path: Path, key: str = "k") -> Settings:
    return Settings(
        agents_base_url="https://api.example",
        agents_api_key=key,
        agents_model="deepseek-flash",
        referee_model="deepseek-flash",
        max_concurrency=4,
        max_cost_per_operation=1.0,
        max_cost_per_episode=3.0,
        universes_dir=tmp_path / "universes",
    )


@pytest.fixture
def studio(tmp_path):
    world = World()
    provider = FakeProvider(world)
    s = Studio(
        settings(tmp_path),
        transport=provider.transport(),
        sleep=no_sleep,
        clock=lambda: datetime(2026, 11, 26, 15, tzinfo=UTC),
    )
    s.world, s.provider = world, provider  # type: ignore[attr-defined]
    yield s
    s.close()


@pytest.fixture
def harbour(studio):
    studio.create_universe("harbour", "Salt Harbour", "es", example="salt-harbour")
    return studio


async def call(client: Client, tool: str, **args) -> tuple[str, bool]:
    result = await client.call_tool(tool, args)
    return result.content[0].text, bool(result.is_error)


async def wait_for(studio: Studio, reply: str):
    task_id = reply.split(":")[0].removeprefix("Started ")
    return await studio.tasks.wait(task_id)


# ------------------------------------------------------------------ over MCP


async def test_the_server_lists_its_tools(studio):
    async with Client(build_server(studio)) as client:
        tools = await client.list_tools()
    assert {t.name for t in tools.tools} == TOOLS
    assert all(t.description for t in tools.tools)


async def test_a_session_over_mcp(studio):
    async with Client(build_server(studio)) as client:
        text, err = await call(client, "open_session")
        assert not err and "No universes yet" in text and "salt-harbour" in text

        text, err = await call(
            client, "create_universe", id="faro", name="El faro", story_language="es"
        )
        assert not err and "phase 1" in text

        text, err = await call(client, "open_session", universe="faro")
        assert "# El faro (faro)" in text and "first session" in text

        text, err = await call(
            client,
            "write_document",
            universe="faro",
            path="bible/core.md",
            body="Un pueblo con un faro que se apaga solo.\n",
        )
        assert not err and "The core has 9 words" in text
        text, _ = await call(client, "read_document", universe="faro", path="bible/core.md")
        assert "title: Core" in text and "faro que se apaga" in text

        text, err = await call(client, "read_document", universe="faro", path="../secrets.md")
        assert err and "not inside" in text

        text, err = await call(
            client,
            "close_session",
            universe="faro",
            summary="Empezamos el universo.",
            decisions=["El faro se apaga solo."],
            pending=["Elenco"],
        )
        assert not err and "sessions/2026-11-26-01.md" in text

        text, _ = await call(client, "open_session", universe="faro")
        assert "Empezamos el universo." in text and "- El faro se apaga solo." in text


async def test_tool_errors_reach_claude_as_messages(studio):
    async with Client(build_server(studio)) as client:
        text, err = await call(client, "open_session", universe="nowhere")
        assert err and "no universe 'nowhere'" in text


# ----------------------------------------------------------- universe tools


def test_characters_need_a_public_line_and_enter_the_canon(harbour):
    with pytest.raises(StudioError, match="public line"):
        harbour.create_character("harbour", "rosa", "Rosa", " ", "Secreto: ninguno.")
    out = harbour.create_character(
        "harbour", "rosa", "Rosa Vidal", "Lleva la panadería.", "Secreto: debe dinero.", 5
    )
    assert "arriving on day 5" in out
    u = harbour.universe("harbour")
    assert u.canon.get_character("rosa").arrival_day == 5
    assert u.read_document("characters/rosa.md").meta["public"] == "Lleva la panadería."
    assert "rosa: Rosa Vidal" in harbour.open_session("harbour")
    assert "(isolated)" in harbour.open_session("harbour")
    with pytest.raises(StudioError, match="already exists"):
        harbour.create_character("harbour", "rosa", "Rosa", "x", "y")

    assert "marta – rosa: acreedora" in harbour.relate(
        "harbour", "rosa", "marta", "acreedora", 6, tension="la deuda"
    )
    assert "changed 1 time" in harbour.relate("harbour", "rosa", "marta", "amigas", 9)
    assert "(isolated)" not in harbour.open_session("harbour")
    assert "ends on day 12" in harbour.relate("harbour", "rosa", "marta", day=12, end=True)


def test_writing_a_document_keeps_its_front_matter_unless_given(harbour):
    harbour.write_document("harbour", "characters/marta.md", "Nueva prosa.\n")
    doc = harbour.universe("harbour").read_document("characters/marta.md")
    assert doc.meta["public"].startswith("Repairs fishing nets") and doc.body == "Nueva prosa.\n"
    harbour.write_document("harbour", "bible/places/bar.md", "Un bar.", {"title": "Bar"})
    assert "bible/places/bar.md" in harbour.read_document("harbour", "bible/places")
    with pytest.raises(StudioError, match="close_session"):
        harbour.write_document("harbour", "sessions/x.md", "no")


def test_disagreements_are_recorded_and_resolved(harbour):
    out = harbour.record_disagreement(
        "harbour", "¿Muere Ion?", "Sí, en el episodio 3.", "No antes del arco 2."
    )
    assert "Disagreement 1 recorded as open" in out
    assert "[1] ¿Muere Ion?" in harbour.open_session("harbour")
    with pytest.raises(StudioError):
        harbour.record_disagreement("harbour", id=1, resolution="Se aplaza")
    out = harbour.record_disagreement(
        "harbour", id=1, resolution="Se aplaza al arco 2.", resolved_how="agreement"
    )
    assert "resolved by agreement" in out
    assert "¿Muere Ion?" not in harbour.open_session("harbour").split("## Cast")[0]


def test_settings_resolve_the_universes_folder_next_to_the_env(tmp_path, monkeypatch):
    env = tmp_path / "studio" / ".env"
    env.parent.mkdir()
    env.write_text("AFTERMATH_UNIVERSES_DIR=./universes\nAGENTS_API_KEY=x\n", encoding="utf-8")
    for var in ("AFTERMATH_UNIVERSES_DIR", "AGENTS_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AFTERMATH_ENV", str(env))
    monkeypatch.chdir(tmp_path)
    assert server_settings().universes_dir == (env.parent / "universes").resolve()


# ---------------------------------------------------------------- simulation


async def test_a_trial_runs_in_the_background_and_leaves_the_canon_alone(harbour):
    u = harbour.universe("harbour")
    facts_before = len(u.canon.facts())
    reply = harbour.run_trial("harbour", rounds=2)
    assert reply.startswith("Started task-1: trial trial-1, 2 round(s), days 3–16")
    task = await wait_for(harbour, reply)
    assert task.state == "done", task.error
    assert task.steps_done == 2 and task.spent_usd > 0
    assert len(u.canon.facts()) == facts_before and not u.canon.arcs()

    status = harbour.task_status(task.id)
    assert "State: done · 2 of 2 round(s)" in status and "nothing entered the canon" in status
    assert "trial-1 (trial): trial-1-r1, trial-1-r2" in harbour.round_summary("harbour")
    assert "# trial-1-r1 · days 3–9" in harbour.round_summary("harbour", "trial-1-r1")

    second = await wait_for(harbour, harbour.run_trial("harbour"))
    assert second.description.startswith("trial trial-2")
    with pytest.raises(StudioError, match="one or two rounds"):
        harbour.run_trial("harbour", rounds=3)


async def test_an_arc_writes_the_canon_and_freezes_the_world_while_it_runs(harbour):
    u = harbour.universe("harbour")
    reply = harbour.run_arc("harbour", rounds=2)
    assert "arc a1, 2 round(s), days 3–16" in reply

    # The job has not started yet: everything the agents read is frozen until it ends.
    with pytest.raises(StudioError, match="while task-1 is simulating"):
        harbour.write_document("harbour", "bible/core.md", "Otro mundo.")
    with pytest.raises(StudioError, match="while task-1"):
        harbour.relate("harbour", "marta", "ion", "rivals", 4)
    with pytest.raises(StudioError, match="already running task-1"):
        harbour.run_trial("harbour")
    assert "Now:" in harbour.task_status("task-1") or "State: running" in harbour.task_status(
        "task-1"
    )

    task = await wait_for(harbour, reply)
    assert task.state == "done", task.error
    assert [a.id for a in u.canon.arcs()] == ["a1"] and u.canon.last_day() >= 3
    assert "a1 (done): a1-r1, a1-r2" in harbour.round_summary("harbour")
    assert "## Canon" in harbour.round_summary("harbour", "a1-r2")
    if vcs.available():
        assert "Simulate arc a1" in vcs._git(u.root, "log", "--oneline").stdout

    with pytest.raises(StudioError, match="already reaches day 16"):
        harbour.run_arc("harbour", "a2", start_day=10)
    with pytest.raises(StudioError, match="already exists"):
        harbour.run_arc("harbour", "a1")
    nxt = await wait_for(harbour, harbour.run_arc("harbour", rounds=1))
    assert nxt.description == "arc a2, 1 round(s), days 17–23"


async def test_a_stopped_arc_says_where_and_why(harbour):
    harbour.world.referee_mode = "always_bad"
    task = await wait_for(harbour, harbour.run_arc("harbour", rounds=2))
    assert task.state == "stopped"
    assert "0 of 2 round(s) done" in task.result and "Stopped at a1-r1" in task.result


async def test_simulations_need_a_key_and_active_characters(tmp_path):
    s = Studio(replace(settings(tmp_path), agents_api_key=""))
    s.create_universe("x", "X", "es", example="salt-harbour")
    with pytest.raises(StudioError, match="AGENTS_API_KEY"):
        s.run_trial("x")
    s.close()
    s = Studio(settings(tmp_path / "2"))
    s.create_universe("y", "Y", "es", example="salt-harbour")
    with pytest.raises(StudioError, match="not an active character"):
        s.run_trial("y", characters=["nobody"])
    s.close()


async def test_task_status_without_tasks(studio):
    assert studio.task_status() == "No tasks have run in this server."
    with pytest.raises(StudioError, match="do not survive a restart"):
        studio.task_status("task-9")
    await asyncio.sleep(0)


async def test_a_session_needs_the_universe_to_declare_its_listener(harbour):
    with pytest.raises(StudioError, match="sessions.listener"):
        harbour.run_session("harbour", "ion")
