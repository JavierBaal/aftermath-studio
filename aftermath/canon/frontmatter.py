"""Markdown documents with YAML front matter.

Every profile, bible section and episode is a Markdown file whose structured data
(id, status, version, voice_id...) sits in a YAML block at the top::

    ---
    id: marta
    status: active
    ---
    Prose that a person reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml

_FENCE = "---"


@dataclass
class Document:
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""

    def dumps(self) -> str:
        body = self.body if self.body.endswith("\n") or not self.body else self.body + "\n"
        if not self.meta:
            return body
        head = yaml.safe_dump(self.meta, allow_unicode=True, sort_keys=False, width=1000)
        return f"{_FENCE}\n{head}{_FENCE}\n{body}"


def loads(text: str) -> Document:
    """Split a Markdown text into front matter and body.

    A text without a leading ``---`` line has no front matter. A front matter block
    that is not a YAML mapping is an error, so broken metadata never passes silently.
    """
    text = text.removeprefix("﻿")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != _FENCE:
        return Document({}, text)
    for i in range(1, len(lines)):
        if lines[i].rstrip("\r\n") == _FENCE:
            meta = yaml.safe_load("".join(lines[1:i])) or {}
            if not isinstance(meta, dict):
                raise ValueError("front matter must be a YAML mapping")
            return Document(meta, "".join(lines[i + 1 :]))
    raise ValueError("front matter is not closed with '---'")
