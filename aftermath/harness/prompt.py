"""How each call is assembled, in the order that makes the most of the provider's cache.

1. Fixed role instructions, including the output format (same for every agent of a role).
2. The bible core (same for every call in the universe).
3. The character profile (same for every call of that character during an arc), or,
   for the referee, the hidden truth no character may read.
4. Variable content last: date, what the character knows, the round's events, the task.

Blocks 1–3 form the prefix the provider caches. Anything that varies between calls
must go in block 4, or the cache misses for everyone after it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel


@dataclass(frozen=True)
class Prefix:
    role_instructions: str
    core: str
    profile: str = ""
    secret: str = ""

    def text(self) -> str:
        parts = [self.role_instructions.strip(), "# Bible core\n\n" + self.core.strip()]
        if self.secret.strip():
            parts.append("# Hidden truth (only you read this)\n\n" + self.secret.strip())
        if self.profile.strip():
            parts.append("# Your character\n\n" + self.profile.strip())
        return "\n\n".join(parts) + "\n"

    def fingerprint(self) -> str:
        """Short hash of the prefix, logged with every call. Calls that should share a
        cache entry must share a fingerprint."""
        return hashlib.sha256(self.text().encode("utf-8")).hexdigest()[:12]


def build_messages(prefix: Prefix, task: str) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": prefix.text()},
        {"role": "user", "content": task.strip()},
    ]


def output_instructions(model: type[BaseModel]) -> str:
    """The answer-format block for a role. Deterministic, so it never breaks the cache."""
    schema = json.dumps(model.model_json_schema(), ensure_ascii=False, sort_keys=True, indent=1)
    return (
        "# Answer format\n\n"
        "When you have everything you need, answer with a single JSON object and nothing "
        "else: no text before or after it, no code fences. It must match this JSON Schema:\n\n"
        f"{schema}\n"
    )
