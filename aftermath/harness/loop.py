"""The agent loop: call → run the tools the model asks for → repeat until it answers.

Every role (characters, referee, continuity checker, cold reader) goes through
``run_agent`` with its own prefix, task, tools and output model.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from aftermath.canon import Canon

from .client import ChatClient
from .pricing import Rates, Usage
from .prompt import Prefix, build_messages
from .tools import Tool


class CapReached(RuntimeError):
    """A spending or size cap was hit. The whole operation stops and Claude is told."""


class AgentFailed(RuntimeError):
    """This agent could not produce a valid answer. The round can go on without it."""


@dataclass
class Caps:
    max_turns: int = 6
    max_output_tokens: int = 4096
    # How many times a rejected answer (cut off, unreadable or invalid) is sent back
    # with the problem before the agent fails.
    max_retries: int = 1


class CostMeter:
    """Money spent in one operation (a round, an arc, an episode), against its cap."""

    def __init__(self, limit_usd: float) -> None:
        self.limit = limit_usd
        self.spent = 0.0
        self.usage = Usage()

    def check(self) -> None:
        if self.spent >= self.limit:
            raise CapReached(f"spent ${self.spent:.4f} of a ${self.limit:.2f} cap")

    def charge(self, cost: float, usage: Usage) -> None:
        self.spent += cost
        self.usage = self.usage + usage


@dataclass
class AgentResult[T: BaseModel]:
    output: T
    turns: int
    cost_usd: float
    usage: Usage
    validation_retries: int
    tool_calls: list[str] = field(default_factory=list)


class _Unreadable(ValueError):
    pass


_FENCE = re.compile(r"^```[a-zA-Z]*\s*$", re.MULTILINE)


def parse_output[T: BaseModel](text: str, model: type[T]) -> T:
    """Find the JSON object in the answer and validate it. Tolerates code fences and
    stray text around the object; nothing else."""
    cleaned = _FENCE.sub("", text or "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise _Unreadable("there is no JSON object in the answer")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as ex:
        raise _Unreadable(f"the JSON is malformed ({ex.msg} at position {ex.pos})") from None
    try:
        return model.model_validate(data)
    except ValidationError as ex:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'root'}: {e['msg']}" for e in ex.errors()[:8]
        )
        raise _Unreadable(f"the JSON does not match the format ({problems})") from None


async def run_agent[T: BaseModel](
    *,
    client: ChatClient,
    rates: Rates,
    model: str,
    prefix: Prefix,
    task: str,
    output_model: type[T],
    meter: CostMeter,
    tools: Sequence[Tool] = (),
    caps: Caps | None = None,
    canon: Canon | None = None,
    actor: str = "",
    operation: str = "",
    temperature: float | None = None,
    validate: Callable[[T], list[str]] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> AgentResult[T]:
    """Run one agent to a validated answer.

    ``validate`` checks what pydantic cannot (ids that must exist, dates inside a
    range...). Its problems are handled like a malformed answer: shown to the model
    once, then the agent fails.
    """
    caps = caps or Caps()
    messages = build_messages(prefix, task)
    by_name = {t.name: t for t in tools}
    specs = [t.spec() for t in tools] or None
    fingerprint = prefix.fingerprint()
    spent, usage, retries, called = 0.0, Usage(), 0, []
    seen: set[tuple[str, str]] = set()

    for turn in range(1, caps.max_turns + 1):
        meter.check()
        last_turn = turn == caps.max_turns
        at = clock()
        resp = await client.complete(
            model,
            messages,
            tools=specs,
            # On the last turn the tools stay declared (so the cached prefix is the same)
            # but the model is told it must answer.
            tool_choice="none" if (specs and last_turn) else None,
            max_tokens=caps.max_output_tokens,
            temperature=temperature,
        )
        cost = rates.cost(model, resp.usage, at)
        meter.charge(cost, resp.usage)
        spent += cost
        usage = usage + resp.usage
        if canon is not None:
            canon.log_event(
                "agent_call",
                actor,
                {
                    "operation": operation,
                    "turn": turn,
                    "prefix": fingerprint,
                    "finish_reason": resp.finish_reason,
                    "tools": [c.name for c in resp.tool_calls],
                    "peak": rates.is_peak(at),
                },
                model=resp.model,
                cache_hit_tokens=resp.usage.cache_hit,
                cache_miss_tokens=resp.usage.cache_miss,
                output_tokens=resp.usage.output,
                cost_usd=cost,
            )

        if resp.tool_calls and not last_turn:
            messages.append(resp.as_message())
            for call in resp.tool_calls:
                called.append(call.name)
                key = (call.name, _canonical(call.arguments))
                if key in seen:
                    content = (
                        f"You already called {call.name} with these arguments; the result is "
                        "earlier in this conversation. Use it, or answer now."
                    )
                else:
                    seen.add(key)
                    content = await _run_tool(by_name, call.name, call.arguments)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
            continue

        try:
            if resp.finish_reason == "length":
                raise _Unreadable(
                    f"the answer was cut off at {caps.max_output_tokens} tokens; be shorter"
                )
            output = parse_output(resp.content, output_model)
            problems = validate(output) if validate else []
            if problems:
                raise _Unreadable("; ".join(problems[:12]))
        except _Unreadable as problem:
            if retries >= caps.max_retries:
                raise AgentFailed(
                    f"{actor or 'agent'}: answer not accepted after {retries} "
                    f"retr{'y' if retries == 1 else 'ies'}: {problem}"
                ) from None
            if last_turn:
                raise AgentFailed(
                    f"{actor or 'agent'}: answer not accepted on the last turn: {problem}"
                ) from None
            retries += 1
            messages.append({"role": "assistant", "content": resp.content or ""})
            messages.append(
                {
                    "role": "user",
                    "content": f"Your answer was not accepted: {problem}. "
                    "Answer again with only the corrected JSON object.",
                }
            )
            continue
        return AgentResult(output, turn, spent, usage, retries, called)

    raise AgentFailed(f"{actor or 'agent'}: no final answer within {caps.max_turns} turns")


async def _run_tool(tools: dict[str, Tool], name: str, arguments: str) -> str:
    tool = tools.get(name)
    if tool is None:
        return f"Error: there is no tool called {name!r}."
    try:
        args = json.loads(arguments or "{}")
        if not isinstance(args, dict):
            raise TypeError
    except (ValueError, TypeError):
        return "Error: the arguments must be a JSON object."
    try:
        return await tool.run(args)
    except Exception as ex:  # noqa: BLE001 - a broken tool must not kill the agent
        return f"Error: {type(ex).__name__}: {ex}"


def _canonical(arguments: str) -> str:
    try:
        return json.dumps(json.loads(arguments or "{}"), sort_keys=True)
    except ValueError:
        return arguments


def summarize(result: AgentResult[Any]) -> dict[str, Any]:
    """Compact numbers for logs and for Claude."""
    u = result.usage
    hit_rate = u.cache_hit / u.input if u.input else 0.0
    return {
        "turns": result.turns,
        "cost_usd": round(result.cost_usd, 6),
        "cache_hit_tokens": u.cache_hit,
        "cache_miss_tokens": u.cache_miss,
        "output_tokens": u.output,
        "cache_hit_rate": round(hit_rate, 3),
        "validation_retries": result.validation_retries,
        "tools": result.tool_calls,
    }
