"""Run the agents of a round in parallel, with the failure policy proven in the prototype:

- everyone runs at once, up to a concurrency limit;
- whoever fails gets a second chance, one at a time;
- if more than half still fail, the round is aborted;
- a spending cap stops everything at once.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from aftermath.canon import Canon

from .client import ProviderError
from .loop import AgentFailed, CapReached

Job = Callable[[], Awaitable[Any]]


class RoundAborted(RuntimeError):
    def __init__(self, failed: dict[str, str]) -> None:
        super().__init__(
            f"{len(failed)} agents failed: " + "; ".join(f"{k}: {v}" for k, v in failed.items())
        )
        self.failed = failed


@dataclass
class BatchOutcome:
    results: dict[str, Any] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)


_AGENT_ERRORS = (AgentFailed, ProviderError)


async def run_batch(
    jobs: Mapping[str, Job],
    *,
    max_concurrency: int = 8,
    canon: Canon | None = None,
    operation: str = "",
) -> BatchOutcome:
    out = BatchOutcome()
    gate = asyncio.Semaphore(max_concurrency)

    async def guarded(name: str, job: Job) -> tuple[str, Any, Exception | None]:
        async with gate:
            try:
                return name, await job(), None
            except _AGENT_ERRORS as ex:
                return name, None, ex

    tasks = [asyncio.create_task(guarded(n, j)) for n, j in jobs.items()]
    try:
        for done in asyncio.as_completed(tasks):
            name, value, error = await done
            if error is None:
                out.results[name] = value
            else:
                out.failed[name] = str(error)
    except CapReached:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise

    for name in list(out.failed):
        _log(canon, "agent_failed", name, operation, out.failed[name], second_chance=True)
        try:
            out.results[name] = await jobs[name]()
            del out.failed[name]
        except _AGENT_ERRORS as ex:
            out.failed[name] = str(ex)
            _log(canon, "agent_failed", name, operation, str(ex), second_chance=False)

    if len(out.failed) > len(jobs) // 2:
        raise RoundAborted(out.failed)
    return out


def _log(
    canon: Canon | None, kind: str, actor: str, operation: str, reason: str, **extra: Any
) -> None:
    if canon is not None:
        canon.log_event(kind, actor, {"operation": operation, "reason": reason[:500], **extra})
