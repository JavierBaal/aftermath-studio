"""Canon store: universe folders (Markdown with YAML front matter) and canon.db (SQLite:
facts, knowledge, relationships, threads, arcs, episodes, disagreements, events)."""

from .frontmatter import Document, loads
from .store import (
    Canon,
    CanonError,
    Character,
    Disagreement,
    Fact,
    Knower,
    KnownFact,
    Relationship,
    Thread,
    rebuild,
)
from .universe import Universe, create_universe, default_universes_dir, open_universe

__all__ = [
    "Canon",
    "CanonError",
    "Character",
    "Disagreement",
    "Document",
    "Fact",
    "Knower",
    "KnownFact",
    "Relationship",
    "Thread",
    "Universe",
    "create_universe",
    "default_universes_dir",
    "loads",
    "open_universe",
    "rebuild",
]
