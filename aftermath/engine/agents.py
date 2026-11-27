"""Special agents and hidden documents.

Most of the cast are people who know only what they have lived. A universe can also
declare *special agents* in ``universe.yaml``: characters of the cast that work
differently, such as an AI that hears everybody's confessions. A special agent:

- reads its own role document (``profile``) instead of its character sheet;
- may know everything the rest of the cast knows (``knows: everyone``), a few days late
  (``lag_days``);
- may act in secret (``hidden``): the referee resolves its actions, but nobody learns
  who was behind them unless they find out in the world;
- receives a ``directive`` with every task: the authors' reins for the current arc,
  written inside the world (the agent never learns it is being steered);
- may run on its own ``model``;
- may have a ``systems`` document: what it perceives and controls of the world beyond
  what people tell it. Its agent reads it after its role, and so does the referee, who
  then writes each round what those systems registered;
- may take its ``turn`` at the end of the round (``turn: end``) instead of with the
  others: it sees what its systems registered and what everybody said in the daily
  sessions, and acts that night through its systems, at most ``max_interventions``
  times.

::

    special_agents:
      alma:
        profile: bible/alma.md
        knows: everyone
        lag_days: 1
        hidden: true
        directive: "This cycle the colony is calm. One small intervention at most."
        systems: bible/systems.md
        turn: end
        max_interventions: 1

Documents whose front matter says ``audience: arbiter_only`` are for the referee: they
reach the referee's prompt and never a character's. A special agent's role document
also reaches the referee, so it knows the rules that agent plays by.
"""

from __future__ import annotations

from dataclasses import dataclass

from aftermath.canon import CanonError, KnownFact, Universe

ARBITER_ONLY = "arbiter_only"


@dataclass(frozen=True)
class SpecialAgent:
    id: str
    profile: str = ""
    knows_everyone: bool = False
    lag_days: int = 1
    hidden: bool = False
    directive: str = ""
    model: str = ""
    systems: str = ""
    turn: str = "round"
    max_interventions: int = 1

    @property
    def acts_at_night(self) -> bool:
        return self.turn == "end"


def special_agents(universe: Universe) -> dict[str, SpecialAgent]:
    raw = universe.config.get("special_agents") or {}
    out = {}
    for cid, spec in raw.items():
        spec = spec or {}
        knows = str(spec.get("knows") or "own").strip()
        if knows not in ("own", "everyone"):
            raise CanonError(f"special agent {cid}: knows must be 'own' or 'everyone'")
        turn = str(spec.get("turn") or "round").strip()
        if turn not in ("round", "end"):
            raise CanonError(f"special agent {cid}: turn must be 'round' or 'end'")
        out[cid] = SpecialAgent(
            id=cid,
            profile=str(spec.get("profile") or "").strip(),
            knows_everyone=knows == "everyone",
            lag_days=max(int(spec.get("lag_days", 1) or 0), 0),
            hidden=bool(spec.get("hidden", False)),
            directive=str(spec.get("directive") or "").strip(),
            model=str(spec.get("model") or "").strip(),
            systems=str(spec.get("systems") or "").strip(),
            turn=turn,
            max_interventions=max(int(spec.get("max_interventions", 1) or 0), 0),
        )
    return out


def knowledge(state: Universe, cid: str, day: int) -> list[KnownFact]:
    """What ``cid`` knows on ``day``. For a special agent that knows everyone's facts,
    that is its own knowledge plus every fact another character knew ``lag_days``
    earlier, learnt ``lag_days`` after they did."""
    canon = state.canon
    own = canon.what_knows(cid, day)
    agent = special_agents(state).get(cid)
    if agent is None or not agent.knows_everyone:
        return own
    seen = {f.id: f for f in own}
    cutoff = day - agent.lag_days
    if cutoff >= 0:
        others = [c for c in canon.characters() if c.id != cid]
        for c in others:
            for f in canon.what_knows(c.id, cutoff):
                if f.id not in seen:
                    seen[f.id] = f.model_copy(
                        update={"since_day": f.since_day + agent.lag_days, "how": f"from {c.id}"}
                    )
    return sorted(seen.values(), key=lambda f: (f.day, f.id))


def profile_text(state: Universe, cid: str) -> str:
    """The sheet a character's agent plays from: a special agent's role document, or
    the character's own profile."""
    agent = special_agents(state).get(cid)
    if agent and agent.profile:
        body = state.read_document(agent.profile).body.strip()
        if agent.systems:
            body += "\n\n" + state.read_document(agent.systems).body.strip()
        return body + "\n"
    return state.read_document(state.canon.get_character(cid).profile).body


def referee_secrets(state: Universe) -> str:
    """Everything only the referee may read: the ``arbiter_only`` documents and the
    special agents' role documents."""
    parts = []
    for rel in state.list_documents("bible"):
        doc = state.read_document(rel)
        if doc.meta.get("audience") == ARBITER_ONLY and doc.body.strip():
            parts.append(f"## {doc.meta.get('title') or rel} ({rel})\n\n{doc.body.strip()}")
    for agent in special_agents(state).values():
        if agent.profile:
            body = state.read_document(agent.profile).body.strip()
            if body:
                parts.append(f"## Role of the special agent {agent.id} ({agent.profile})\n\n{body}")
        if agent.systems:
            body = state.read_document(agent.systems).body.strip()
            if body:
                parts.append(
                    f"## Systems of the special agent {agent.id} ({agent.systems})\n\n{body}"
                )
    return "\n\n".join(parts)


def systems_agent(state: Universe) -> SpecialAgent | None:
    """The special agent whose systems the referee logs, if any (the first one)."""
    return next((a for a in special_agents(state).values() if a.systems), None)
