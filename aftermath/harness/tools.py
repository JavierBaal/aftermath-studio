"""Tools that agents can call during a turn.

Every tool answers only what its agent can know on the current in-world day. The
harness applies that filter, not the model: an agent cannot ask its way into a fact it
has not learnt, another character's secrets, or the future.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from aftermath.canon import CanonError, Universe

Handler = Callable[[dict[str, Any]], str | Awaitable[str]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def spec(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    async def run(self, args: dict[str, Any]) -> str:
        out = self.handler(args)
        if inspect.isawaitable(out):
            out = await out
        return out


_NO_ARGS: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}


def agent_tools(
    universe: Universe,
    character: str,
    day: int,
    *,
    knowledge_in_task: bool = False,
    facts_cut: bool = False,
    known: Callable[[], list[Any]] | None = None,
    own_profile: str | None = None,
) -> list[Tool]:
    """The standard tool set for a character agent on ``day``. The order and wording
    are fixed, because tool definitions are part of the cached prefix.

    In a round, the task already carries what the character knows and their
    relationships (``knowledge_in_task``), so ``relationships`` is left out and
    ``what_i_know`` is offered only when the task's list of facts was cut
    (``facts_cut``). Agents called those tools anyway when they were listed, which
    cost a turn for nothing.

    ``known`` and ``own_profile`` replace the character's knowledge and sheet for
    special agents (see ``aftermath.engine.agents``)."""
    canon = universe.canon
    me = canon.get_character(character)
    if me is None:
        raise CanonError(f"unknown character {character!r}")

    def what_i_know(_: dict[str, Any]) -> str:
        facts = known() if known else canon.what_knows(character, day)
        if not facts:
            return "You know nothing yet beyond the bible and your own profile."
        return "\n".join(
            f"- [{f.id}] day {f.day}: {f.text} (you {f.how}, day {f.since_day})" for f in facts
        )

    def relationships(_: dict[str, Any]) -> str:
        rels = canon.relationships(character=character, day=day)
        if not rels:
            return "You have no relationships on record."
        lines = []
        for r in rels:
            other = canon.get_character(r.b if r.a == character else r.a)
            line = f"- {other.name} ({other.id}): {r.type}"
            if r.tension:
                line += f"; tension: {r.tension}"
            if r.past:
                line += f"; past: {r.past}"
            lines.append(line)
        return "\n".join(lines)

    def character_profile(args: dict[str, Any]) -> str:
        who = str(args.get("id") or "").strip()
        other = canon.get_character(who)
        if other is None or other.arrival_day > day:
            return f"There is no character with id {who!r}."
        if other.id == character:
            if own_profile is not None:
                return own_profile.strip()
            return universe.read_document(other.profile).body.strip()
        # Other people's profiles hold their secrets and inner life: an agent only
        # sees who they are to it.
        rel = [
            r for r in canon.relationships(character=character, day=day) if other.id in (r.a, r.b)
        ]
        known = f"{other.name} ({other.id}), status: {other.status}."
        public = universe.public_description(other.id)
        if public:
            known += f" {public}"
        if rel:
            known += (
                f" To you: {rel[0].type}"
                + (f"; tension: {rel[0].tension}" if rel[0].tension else "")
                + "."
            )
        else:
            known += " You have no particular relationship with them."
        return known

    def consult_bible(args: dict[str, Any]) -> str:
        section = str(args.get("section") or "").strip().removesuffix(".md")
        places = sorted(PurePosixPath(p).stem for p in universe.list_documents("bible/places"))
        if not section:
            return "Sections: history" + "".join(f", places/{p}" for p in places)
        if section == "history":
            rel = "bible/history.md"
        elif section.startswith("places/") and section.removeprefix("places/") in places:
            rel = f"bible/{section}.md"
        else:
            return f"No section {section!r}. Call consult_bible with no section to list them."
        doc = universe.read_document(rel)
        if str(doc.meta.get("audience") or "all") != "all":
            # Referee-only and special agents' documents never reach a character.
            return f"No section {section!r}. Call consult_bible with no section to list them."
        return doc.body.strip() or "(empty)"

    tools = [
        Tool(
            "what_i_know",
            "List the facts you know today, with when and how you learnt each one.",
            _NO_ARGS,
            what_i_know,
        ),
        Tool(
            "relationships",
            "List your current relationships: who, what they are to you, and the tension between you.",
            _NO_ARGS,
            relationships,
        ),
        Tool(
            "character_profile",
            "Your own full profile, or what you know about another character.",
            {
                "type": "object",
                "properties": {"id": {"type": "string", "description": "Character id."}},
                "required": ["id"],
                "additionalProperties": False,
            },
            character_profile,
        ),
        Tool(
            "consult_bible",
            "Read a section of the world's bible beyond the core: its history or a place. "
            "Call it with no section to list what exists.",
            {
                "type": "object",
                "properties": {
                    "section": {"type": "string", "description": "'history' or 'places/<name>'."}
                },
                "additionalProperties": False,
            },
            consult_bible,
        ),
    ]
    if knowledge_in_task:
        tools = [t for t in tools if t.name != "relationships"]
        if not facts_cut:
            tools = [t for t in tools if t.name != "what_i_know"]
    return tools
