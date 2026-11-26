"""Long operations run in the background so the conversation with Claude never blocks.

A tool that starts one (a trial, an arc) returns a task id at once; Claude asks for its
state later with ``task_status``. Tasks live in the server process: if the process
stops, a running task stops with it, and what it already wrote to the canon stays
(every round is one transaction).
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

TaskState = Literal["running", "done", "stopped", "failed"]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class Task:
    id: str
    kind: str
    universe: str
    description: str
    total_steps: int
    state: TaskState = "running"
    steps_done: int = 0
    current: str = ""
    spent_usd: float = 0.0
    started_at: str = field(default_factory=_now)
    finished_at: str = ""
    result: str = ""
    error: str = ""
    _job: asyncio.Task[Any] | None = field(default=None, repr=False)

    def progress(
        self, current: str = "", steps_done: int | None = None, spent: float | None = None
    ) -> None:
        if current:
            self.current = current
        if steps_done is not None:
            self.steps_done = steps_done
        if spent is not None:
            self.spent_usd = spent


Job = Callable[[Task], Awaitable[tuple[TaskState, str]]]


class TaskRegistry:
    """Background jobs, one at a time per universe."""

    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._ids = itertools.count(1)

    def running(self, universe: str) -> Task | None:
        return next(
            (t for t in self._tasks.values() if t.universe == universe and t.state == "running"),
            None,
        )

    def start(self, kind: str, universe: str, description: str, total_steps: int, job: Job) -> Task:
        busy = self.running(universe)
        if busy:
            raise RuntimeError(
                f"{universe} is already running {busy.id} ({busy.description}); "
                "wait for it to finish"
            )
        task = Task(f"task-{next(self._ids)}", kind, universe, description, total_steps)

        async def run() -> None:
            try:
                task.state, task.result = await job(task)
            except Exception as ex:  # noqa: BLE001 - a background job must report, not crash
                task.state, task.error = "failed", f"{type(ex).__name__}: {ex}"
            finally:
                task.finished_at = _now()

        task._job = asyncio.get_running_loop().create_task(run())
        self._tasks[task.id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def all(self, universe: str | None = None) -> list[Task]:
        return [t for t in self._tasks.values() if universe in (None, t.universe)]

    async def wait(self, task_id: str) -> Task:
        """Wait for a task to finish (tests and the command line; tools never wait)."""
        task = self._tasks[task_id]
        if task._job:
            await asyncio.shield(task._job)
        return task
