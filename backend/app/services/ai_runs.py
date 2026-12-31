"""AI 对话运行管理：后台执行、事件缓冲、断线重连（SSE 事件回放）与取消。

对话生成与 HTTP 连接解耦：客户端断开不会中止生成，后台任务完成后会持久化消息；
客户端可通过 run_id + after 序号重连事件流，或取消进行中的生成（保留已生成内容）。
"""

from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

RUN_RETENTION_SECONDS = 600
MAX_RUNS = 300


@dataclass
class RunState:
    run_id: str
    session_id: int
    owner_id: int
    condition: asyncio.Condition
    events: list[tuple[int, str, dict[str, Any]]] = field(default_factory=list)
    status: str = "running"  # running / done / cancelled / error
    task: asyncio.Task | None = None
    cancel_requested: bool = False
    error: str = ""
    created_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None

    @property
    def done(self) -> bool:
        return self.status != "running"

    @property
    def last_seq(self) -> int:
        return self.events[-1][0] if self.events else 0


_RUNS: dict[str, RunState] = {}


def _cleanup(now: float | None = None) -> None:
    now = now or time.monotonic()
    expired = [
        rid
        for rid, run in _RUNS.items()
        if run.finished_at is not None and now - run.finished_at > RUN_RETENTION_SECONDS
    ]
    for rid in expired:
        _RUNS.pop(rid, None)
    if len(_RUNS) > MAX_RUNS:
        finished = sorted(
            (run for run in _RUNS.values() if run.finished_at is not None),
            key=lambda r: r.finished_at or 0,
        )
        for run in finished[: len(_RUNS) - MAX_RUNS]:
            _RUNS.pop(run.run_id, None)


def create_run(session_id: int, owner_id: int) -> RunState:
    _cleanup()
    run = RunState(
        run_id="run_" + secrets.token_urlsafe(12),
        session_id=session_id,
        owner_id=owner_id,
        condition=asyncio.Condition(),
    )
    _RUNS[run.run_id] = run
    return run


def get_run(run_id: str, owner_id: int | None = None) -> RunState | None:
    _cleanup()
    run = _RUNS.get(run_id)
    if run is None:
        return None
    if owner_id is not None and run.owner_id != owner_id:
        return None
    return run


async def emit(run: RunState, name: str, data: dict[str, Any]) -> int:
    async with run.condition:
        seq = (run.events[-1][0] if run.events else 0) + 1
        run.events.append((seq, name, data))
        run.condition.notify_all()
    return seq


async def finish(run: RunState, status: str, *, error: str = "") -> None:
    async with run.condition:
        if run.status == "running":
            run.status = status
            if error:
                run.error = error
            run.finished_at = time.monotonic()
        run.condition.notify_all()


async def follow(run: RunState, after: int = 0):
    """从 seq > after 开始持续产出事件，直到运行结束。"""
    idx = 0
    while True:
        async with run.condition:
            while idx < len(run.events) and run.events[idx][0] <= after:
                idx += 1
            while idx >= len(run.events) and not run.done:
                await run.condition.wait()
            batch = run.events[idx:]
            idx = len(run.events)
            done = run.done
        for seq, name, data in batch:
            yield seq, name, data
        if done and not batch:
            return


async def wait_done(run: RunState, timeout: float = 5.0) -> None:
    async with run.condition:
        if run.done:
            return
        try:
            await asyncio.wait_for(run.condition.wait_for(lambda: run.done), timeout=timeout)
        except (asyncio.TimeoutError, TimeoutError):
            pass
