"""A scripted stand-in for an OpenAI-compatible provider. Tests never call real APIs."""

from __future__ import annotations

import json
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
