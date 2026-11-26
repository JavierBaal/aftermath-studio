"""Create a universe from a seed folder (documents plus ``seed.yaml``), such as the
example in ``examples/salt-harbour``."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import yaml

from .universe import DOCUMENT_DIRS, Universe, create_universe


def seed_universe(
    seed_dir: str | os.PathLike,
    universes_dir: str | os.PathLike,
    slug: str | None = None,
    *,
    git: bool = True,
) -> Universe:
    seed_dir = Path(seed_dir)
    spec = yaml.safe_load((seed_dir / "seed.yaml").read_text(encoding="utf-8"))
    universe = create_universe(
        universes_dir, slug or spec["id"], spec["name"], spec.get("story_language", "en"), git=False
    )
    for folder in DOCUMENT_DIRS:
        src = seed_dir / folder
        if src.is_dir():
            shutil.copytree(src, universe.root / folder, dirs_exist_ok=True)

    canon = universe.canon
    with canon.transaction():
        for c in spec.get("characters") or []:
            canon.add_character(
                c["id"], c["name"], c["profile"], c.get("arrival_day", 0), c.get("status", "active")
            )
        for r in spec.get("relationships") or []:
            canon.relate(
                r["a"], r["b"], r["type"], r["day"], r.get("tension", ""), r.get("past", "")
            )
        for f in spec.get("facts") or []:
            fact = canon.add_fact(
                f["text"], f["day"], f.get("origin", "author"), f.get("source", "seed")
            )
            for k in f.get("known_by") or []:
                canon.grant_knowledge(k["character"], fact.id, k["since"], k["how"])
    if git:
        from . import vcs

        if vcs.init(universe.root):
            universe.commit(f"Create universe {spec['name']} from seed")
    return universe
