"""Simulation engine: rounds in which the characters act and a referee turns what they
did into canon, grouped in arcs of a few in-world weeks, plus throwaway trials, and
private sessions between a character and a special agent."""

from .models import Action, CharacterTurn, ClosedThread, NewFact, RoundResolution, Tell, Witness
from .rounds import ArcOutcome, Engine, RoundOutcome, RoundSpec, run_arc, run_round
from .sessions import SessionOutcome, run_session

__all__ = [
    "Action",
    "ArcOutcome",
    "CharacterTurn",
    "ClosedThread",
    "Engine",
    "NewFact",
    "RoundOutcome",
    "RoundResolution",
    "RoundSpec",
    "SessionOutcome",
    "Tell",
    "Witness",
    "run_arc",
    "run_round",
    "run_session",
]
