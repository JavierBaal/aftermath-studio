"""A small async client for OpenAI-compatible chat APIs (DeepSeek by default)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Self

import httpx

from .pricing import Usage


class ProviderError(RuntimeError):
    """The provider refused or failed the request after retries."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON text, exactly as the model wrote it


@dataclass
class ChatResponse:
    content: str
    tool_calls: list[ToolCall]
    usage: Usage
    model: str
    finish_reason: str
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    def as_message(self) -> dict[str, Any]:
        """The assistant turn to append to the history. Reasoning text is left out on
        purpose: some providers reject it when it is sent back."""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": c.arguments},
                }
                for c in self.tool_calls
            ]
        return msg


_RETRYABLE = {408, 409, 429, 500, 502, 503, 504}


class ChatClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 180.0,
        retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not api_key:
            raise ProviderError("no API key: set AGENTS_API_KEY in your environment or .env")
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )
        self._retries = retries
        self._sleep = sleep

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def complete(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> ChatResponse:
        body: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
        if tools:
            body["tools"] = tools
            if tool_choice:
                body["tool_choice"] = tool_choice
        if max_tokens:
            body["max_tokens"] = max_tokens
        if temperature is not None:
            body["temperature"] = temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = await self._request("POST", "/chat/completions", json=body)
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as ex:
            raise ProviderError(f"unexpected response shape: {str(data)[:300]}") from ex
        calls = [
            ToolCall(c["id"], c["function"]["name"], c["function"].get("arguments") or "{}")
            for c in message.get("tool_calls") or []
        ]
        return ChatResponse(
            content=message.get("content") or "",
            tool_calls=calls,
            usage=Usage.from_api(data.get("usage")),
            model=data.get("model") or model,
            finish_reason=choice.get("finish_reason") or "",
            raw=data,
        )

    async def balance(self) -> dict[str, float]:
        """Account balance by currency (DeepSeek's ``GET /user/balance``)."""
        data = await self._request("GET", "/user/balance")
        return {b["currency"]: float(b["total_balance"]) for b in data.get("balance_infos") or []}

    async def _request(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        last = ""
        for attempt in range(self._retries + 1):
            if attempt:
                await self._sleep(2.0 * 2 ** (attempt - 1))
            try:
                r = await self._http.request(method, path, **kw)
            except httpx.TransportError as ex:
                last = f"network error: {type(ex).__name__}: {ex}"
                continue
            if r.status_code in _RETRYABLE:
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                continue
            if r.status_code >= 400:
                raise ProviderError(f"HTTP {r.status_code}: {r.text[:300]}", r.status_code)
            try:
                return r.json()
            except json.JSONDecodeError as ex:
                raise ProviderError(f"response is not JSON: {r.text[:300]}") from ex
        raise ProviderError(f"gave up after {self._retries + 1} attempts; last: {last}")
