"""What a universe declares in ``universe.yaml`` beyond its cast: its sessions and the
pace the authors want."""

from __future__ import annotations

from dataclasses import dataclass

from aftermath.canon import CanonError, Universe

from .agents import special_agents


@dataclass(frozen=True)
class SessionConfig:
    listener: str
    opening: tuple[str, str] | None = None
    closing: tuple[str, str] | None = None
    max_exchanges: int = 8
    max_facts: int = 3
    max_threads: int = 1
    daily: bool = False
    candidates: int = 2


def session_config(universe: Universe) -> SessionConfig:
    raw = universe.config.get("sessions") or {}
    listener = str(raw.get("listener") or "").strip()
    if not listener:
        raise CanonError("this universe has no sessions: set sessions.listener in universe.yaml")
    if listener not in special_agents(universe):
        raise CanonError(f"the session listener {listener!r} must be a special agent")

    def pair(key: str) -> tuple[str, str] | None:
        value = raw.get(key)
        if not value:
            return None
        if not isinstance(value, list) or len(value) != 2:
            raise CanonError(f"sessions.{key} is two lines: the visitor's and the listener's")
        return str(value[0]), str(value[1])

    return SessionConfig(
        listener=listener,
        opening=pair("opening"),
        closing=pair("closing"),
        max_exchanges=max(int(raw.get("max_exchanges") or 8), 1),
        max_facts=max(int(raw.get("max_facts") or 3), 1),
        max_threads=max(int(raw.get("max_threads", 1) or 0), 0),
        daily=bool(raw.get("daily", False)),
        candidates=max(int(raw.get("candidates", 2) or 0), 0),
    )


def maybe_session_config(universe: Universe) -> SessionConfig | None:
    """The universe's sessions, or None if it has none."""
    if not (universe.config.get("sessions") or {}).get("listener"):
        return None
    return session_config(universe)


def pacing(universe: Universe) -> str:
    """The authors' pace for the referee (``pacing`` in universe.yaml): how much of the
    hidden truth may surface now. Written for the referee, never shown to a character."""
    return str(universe.config.get("pacing") or "").strip()
