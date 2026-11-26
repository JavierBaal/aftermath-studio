"""Git for universe folders: every approval becomes a commit (US-17).

Git is optional. Without it, a universe still works; it just has no history.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

_FALLBACK_IDENTITY = ("-c", "user.name=Aftermath Studio", "-c", "user.email=aftermath@localhost")


def available() -> bool:
    return shutil.which("git") is not None


def _git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=check,
    )


def init(path: Path) -> bool:
    if not available():
        return False
    _git(path, "init", "-q")
    return True


def is_repo(path: Path) -> bool:
    return available() and (path / ".git").exists()


def commit(path: Path, message: str) -> str | None:
    """Stage everything and commit. Returns the short hash, or None if nothing changed
    or the folder is not under git."""
    if not is_repo(path):
        return None
    _git(path, "add", "-A")
    if not _git(path, "status", "--porcelain").stdout.strip():
        return None
    has_identity = bool(_git(path, "config", "user.email", check=False).stdout.strip())
    identity = () if has_identity else _FALLBACK_IDENTITY
    _git(path, *identity, "commit", "-q", "-m", message)
    return _git(path, "rev-parse", "--short", "HEAD").stdout.strip()
