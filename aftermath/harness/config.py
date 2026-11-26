"""Settings read from the environment or a local ``.env``. Keys never leave the machine."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    agents_base_url: str
    agents_api_key: str
    agents_model: str
    referee_model: str
    max_concurrency: int
    max_cost_per_operation: float
    max_cost_per_episode: float
    universes_dir: Path


def load_settings(env_file: str | os.PathLike | None = ".env") -> Settings:
    """Read settings. Values already in the environment win over the ``.env`` file."""
    if env_file and Path(env_file).exists():
        load_dotenv(env_file, override=False)
    model = os.environ.get("AGENTS_MODEL", "deepseek-flash")
    return Settings(
        agents_base_url=os.environ.get("AGENTS_BASE_URL", "https://api.deepseek.com"),
        agents_api_key=os.environ.get("AGENTS_API_KEY", "").strip(),
        agents_model=model,
        referee_model=os.environ.get("REFEREE_MODEL", model),
        max_concurrency=int(os.environ.get("AGENTS_MAX_CONCURRENCY", "8")),
        max_cost_per_operation=float(os.environ.get("MAX_COST_PER_OPERATION", "1.00")),
        max_cost_per_episode=float(os.environ.get("MAX_COST_PER_EPISODE", "3.00")),
        universes_dir=Path(os.environ.get("AFTERMATH_UNIVERSES_DIR", "./universes")).expanduser(),
    )
