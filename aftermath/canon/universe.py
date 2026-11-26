"""A universe is a folder: Markdown documents, ``universe.yaml`` and the canon.

<universe>/
  universe.yaml     name, phase, bible version, story language, settings
  bible/            core.md, places/, history.md, voice.md, amendments.md
  characters/       one .md per character
  visual-kit/
  arcs/<arc>/
  episodes/<NNN>/
  sessions/
  canon.db          working copy, not versioned (rebuilt from canon.jsonl)
  canon.jsonl       readable dump, versioned
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

import yaml

from . import vcs
from .frontmatter import Document, loads
from .store import Canon, CanonError

CONFIG = "universe.yaml"
DB = "canon.db"
DUMP = "canon.jsonl"

# Folders whose Markdown documents can be read and written through the tool.
DOCUMENT_DIRS = ("bible", "characters", "visual-kit", "arcs", "episodes", "sessions")
CORE = "bible/core.md"
CORE_WORD_LIMIT = 3000

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

_BIBLE_STUBS = {
    "bible/core.md": "Core",
    "bible/history.md": "History",
    "bible/voice.md": "Voice guide",
    "bible/amendments.md": "Amendments",
}

_GITIGNORE = """\
# canon.db is rebuilt from canon.jsonl; the dump is what gets versioned.
canon.db
canon.db-journal
canon.db-wal
canon.db-shm
*.tmp
"""


def default_universes_dir() -> Path:
    return Path(os.environ.get("AFTERMATH_UNIVERSES_DIR", "./universes")).expanduser()


class Universe:
    def __init__(self, root: Path, config: dict[str, Any], canon: Canon) -> None:
        self.root = root
        self.config = config
        self.canon = canon

    @property
    def id(self) -> str:
        return self.config["id"]

    def save_config(self) -> None:
        text = yaml.safe_dump(self.config, allow_unicode=True, sort_keys=False, width=1000)
        (self.root / CONFIG).write_text(text, encoding="utf-8", newline="\n")

    # ----------------------------------------------------------------- documents

    def path_of(self, relative: str) -> Path:
        """Resolve a document path inside the universe, refusing anything outside the
        document folders (no ``..``, no absolute paths, no canon files)."""
        rel = Path(relative)
        if rel.is_absolute() or not rel.parts or rel.parts[0] not in DOCUMENT_DIRS:
            raise CanonError(f"{relative!r} is not inside {', '.join(DOCUMENT_DIRS)}")
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise CanonError(f"{relative!r} points outside the universe")
        if path.suffix != ".md":
            raise CanonError("documents are Markdown files (.md)")
        return path

    def read_document(self, relative: str) -> Document:
        path = self.path_of(relative)
        if not path.exists():
            raise CanonError(f"{relative} does not exist")
        return loads(path.read_text(encoding="utf-8"))

    def write_document(self, relative: str, document: Document) -> Path:
        path = self.path_of(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".md.tmp")
        tmp.write_text(document.dumps(), encoding="utf-8", newline="\n")
        os.replace(tmp, path)
        return path

    def list_documents(self, folder: str = "") -> list[str]:
        """Relative paths of the Markdown documents under ``folder`` (all folders if empty)."""
        folders = [folder] if folder else list(DOCUMENT_DIRS)
        out = []
        for f in folders:
            if Path(f).parts[0] not in DOCUMENT_DIRS:
                raise CanonError(f"{f!r} is not a document folder")
            base = self.root / f
            if base.is_dir():
                out += [p.relative_to(self.root).as_posix() for p in base.rglob("*.md")]
        return sorted(out)

    def public_description(self, character: str) -> str:
        """What everybody in the world knows about a character: the ``public`` field of
        their profile's front matter. The rest of the profile (secret, fears, inner life)
        stays with the character's own agent."""
        c = self.canon.get_character(character)
        if c is None:
            raise CanonError(f"unknown character {character!r}")
        try:
            return str(self.read_document(c.profile).meta.get("public") or "").strip()
        except CanonError:
            return ""

    def core_words(self) -> int:
        """Words in the core, which goes in front of every agent call; keep it under
        ``CORE_WORD_LIMIT``."""
        return len(self.read_document(CORE).body.split())

    # ------------------------------------------------------------------- history

    def commit(self, message: str) -> str | None:
        return vcs.commit(self.root, message)

    def close(self) -> None:
        self.canon.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def create_universe(
    universes_dir: str | os.PathLike,
    slug: str,
    name: str,
    story_language: str,
    *,
    git: bool = True,
) -> Universe:
    """Create an empty universe in phase 1, with its folders, bible stubs and canon."""
    if not _SLUG.match(slug):
        raise CanonError("the universe id uses lowercase letters, digits and hyphens")
    root = Path(universes_dir) / slug
    if root.exists():
        raise CanonError(f"{root} already exists")
    root.mkdir(parents=True)
    for d in ("bible/places", "characters", "visual-kit", "arcs", "episodes", "sessions"):
        (root / d).mkdir(parents=True)

    config: dict[str, Any] = {
        "id": slug,
        "name": name,
        "phase": 1,
        "bible_version": "0.1",
        "story_language": story_language,
        "created": datetime.now(UTC).date().isoformat(),
        # Decided per universe during phase 1; None means "not decided yet".
        "settings": {
            "narrative_format": None,
            "single_place": None,
            "cast_size": None,
            "characters_can_die": None,
            "published_continuity_errors": None,
            "calendar": None,
        },
    }
    canon = Canon.create(root / DB, root / DUMP)
    universe = Universe(root, config, canon)
    universe.save_config()
    for rel, title in _BIBLE_STUBS.items():
        universe.write_document(rel, Document({"title": title}, ""))
    (root / ".gitignore").write_text(_GITIGNORE, encoding="utf-8", newline="\n")
    if git and vcs.init(root):
        universe.commit(f"Create universe {name}")
    return universe


def open_universe(path: str | os.PathLike) -> Universe:
    root = Path(path)
    config_path = root / CONFIG
    if not config_path.exists():
        raise CanonError(f"{root} is not a universe (no {CONFIG})")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    canon = Canon.open(root / DB, root / DUMP)
    return Universe(root, config, canon)
