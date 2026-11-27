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
- may run on its own ``model``.

::

    special_agents:
      alma:
        profile: bible/alma.md
        knows: everyone
        lag_days: 1
        hidden: true
        directive: "This cycle the colony is calm. One small intervention at most."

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


def special_agents(universe: Universe) -> dict[str, SpecialAgent]:
    raw = universe.config.get("special_agents") or {}
    out = {}
    for cid, spec in raw.items():
        spec = spec or {}
        knows = str(spec.get("knows") or "own").strip()
        if knows not in ("own", "everyone"):
            raise CanonError(f"special agent {cid}: knows must be 'own' or 'everyone'")
        out[cid] = SpecialAgent(
            id=cid,
            profile=str(spec.get("profile") or "").strip(),
            knows_everyone=knows == "everyone",
            lag_days=max(int(spec.get("lag_days", 1) or 0), 0),
            hidden=bool(spec.get("hidden", False)),
            directive=str(spec.get("directive") or "").strip(),
            model=str(spec.get("model") or "").strip(),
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
        return state.read_document(agent.profile).body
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
    return "\n\n".join(parts)
