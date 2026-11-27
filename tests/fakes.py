"""A scripted stand-in for an OpenAI-compatible provider. Tests never call real APIs."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import httpx


def reply(
    content: str = "", *, hit: int = 0, miss: int = 100, out: int = 50, finish: str = "stop"
) -> dict:
    return {
        "model": "deepseek-flash",
        "choices": [
            {"message": {"role": "assistant", "content": content}, "finish_reason": finish}
        ],
        "usage": {
            "prompt_cache_hit_tokens": hit,
            "prompt_cache_miss_tokens": miss,
            "completion_tokens": out,
        },
    }


def tool_reply(
    *calls: tuple[str, dict | str], hit: int = 0, miss: int = 100, out: int = 20
) -> dict:
    tool_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {
                "name": name,
                "arguments": args if isinstance(args, str) else json.dumps(args),
            },
        }
        for i, (name, args) in enumerate(calls)
    ]
    data = reply(hit=hit, miss=miss, out=out, finish="tool_calls")
    data["choices"][0]["message"]["tool_calls"] = tool_calls
    return data


class FakeProvider:
    """Answers chat requests from a script (a list, or a function of the request body)."""

    def __init__(self, script: list[Any] | Callable[[dict], Any]) -> None:
        self.script = script
        self.requests: list[dict] = []
        self.balance = 10.0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/user/balance"):
            return httpx.Response(
                200,
                json={
                    "is_available": True,
                    "balance_infos": [{"currency": "USD", "total_balance": str(self.balance)}],
                },
            )
        body = json.loads(request.content)
        self.requests.append(body)
        item = self.script(body) if callable(self.script) else self.script.pop(0)
        if isinstance(item, httpx.Response):
            return item
        if isinstance(item, Exception):
            raise item
        return httpx.Response(200, json=item)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


async def no_sleep(_: float) -> None:
    return None


# ------------------------------------------------------- a whole simulated world

ROUND = re.compile(r"# Round (\S+): days (\d+) to (\d+)")
ACTION = re.compile(r"\[(\w+/\d+)\] day (\d+)")
WHO = re.compile(r"## What (.+?) knows")


def character_answer(user: str, **overrides) -> str:
    _, start, _ = ROUND.search(user).groups()
    name = WHO.search(user).group(1)
    turn = {
        "intent": f"{name} wants a quiet week.",
        "actions": [
            {"day": int(start), "where": "the harbour", "what": f"{name} walks along the harbour."}
        ],
        "private": "I am tired.",
    }
    turn.update(overrides)
    return json.dumps(turn)


def referee_answer(user: str, *, skip_last: bool = False) -> str:
    actions = ACTION.findall(user.split("## What the characters did")[1])
    if skip_last:
        actions = actions[:-1]
    facts = [
        {
            "key": f"n{i}",
            "text": f"Action {aid} happened.",
            "day": int(day),
            "from_actions": [aid],
            "known_by": [{"character": aid.split("/")[0], "since_day": int(day), "how": "did it"}],
        }
        for i, (aid, day) in enumerate(actions, 1)
    ]
    return json.dumps(
        {"summary": "A quiet week.", "facts": facts, "open_threads": ["Who rings the bell?"]}
    )


class World:
    """Fake provider that plays every character and the referee."""

    def __init__(self):
        self.referee_calls = 0
        self.character_calls = 0
        self.referee_mode = "ok"  # ok | skip_once | skip_twice | always_bad
        self.character_override = None

    def __call__(self, body):
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if system.startswith("You are the referee"):
            self.referee_calls += 1
            if self.referee_mode == "always_bad":
                return reply("not json")
            skip = (self.referee_mode == "skip_once" and self.referee_calls == 1) or (
                self.referee_mode == "skip_twice" and self.referee_calls <= 2
            )
            return reply(referee_answer(user, skip_last=skip), hit=500, miss=500)
        self.character_calls += 1
        if self.character_override and self.character_calls == 1:
            return reply(json.dumps(self.character_override))
        return reply(character_answer(user), hit=400, miss=200)
