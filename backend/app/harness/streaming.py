"""流式事件队列（P7）：图内生产 token，图外消费成 SSE。

为什么队列不能放进 AgentState：
    AgentState 会被 Postgres Checkpointer 序列化落库，而 ``asyncio.Queue``
    无法序列化——塞进 state 会让 checkpoint 直接崩，P6 建立的跨进程恢复
    能力随之失效。

所以用「按 request_id 的外部注册表」：SSE 端点在跑图前注册一个队列并拿到
request_id，把 request_id 放进 state（字符串，可序列化），``_generate`` 节点
据此把 token 推进队表；端点在图外面 await 队列并转成 SSE 事件。

生命周期：注册 → 跑图 → 收尾（done/error）→ 注销。两条路径都必须注销，
否则长会话下注册表会一直增长。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

# 事件类型：与 SSE 协议一一对应
EVENT_STATUS = "status"
EVENT_TOKEN = "token"
EVENT_CITATION = "citation"
EVENT_TOOL_START = "tool_start"
EVENT_TOOL_RESULT = "tool_result"
EVENT_NEEDS_APPROVAL = "needs_approval"
EVENT_HANDOFF = "handoff"
EVENT_DONE = "done"
EVENT_ERROR = "error"


@dataclass
class StreamEvent:
    """一条流式事件。``seq`` 用于断线续传（Last-Event-ID）。"""

    type: str
    data: dict[str, Any] = field(default_factory=dict)
    seq: int = 0
    ts: float = field(default_factory=time.monotonic)

    def to_sse(self) -> str:
        """渲染成 SSE 帧（id + event + data 三行 + 空行）。"""
        import json

        payload = json.dumps(self.data, ensure_ascii=False)
        return f"id: {self.seq}\nevent: {self.type}\ndata: {payload}\n\n"


class StreamHub:
    """按 request_id 管理事件队列。

    端点调用 ``open()`` 拿到 request_id 与队列；``_generate`` 用
    ``emit()`` 推事件；端点 ``close()`` 注销。
    """

    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue[StreamEvent | None]] = {}
        self._seq: dict[str, int] = {}

    def open(self, request_id: str) -> asyncio.Queue[StreamEvent | None]:
        """注册一条流，返回事件队列（None 表示流结束）。"""
        queue: asyncio.Queue[StreamEvent | None] = asyncio.Queue()
        self._queues[request_id] = queue
        self._seq[request_id] = 0
        return queue

    def is_open(self, request_id: str | None) -> bool:
        return bool(request_id) and request_id in self._queues

    def emit(self, request_id: str | None, event_type: str, **data: Any) -> None:
        """推一条事件。未注册（非流式请求）时静默忽略。

        刻意不抛异常：``_generate`` 是主链路，流式只是增强——队列不在不该
        让整个回答失败。
        """
        if not request_id:
            return
        queue = self._queues.get(request_id)
        if queue is None:
            return
        self._seq[request_id] = self._seq.get(request_id, 0) + 1
        try:
            queue.put_nowait(
                StreamEvent(type=event_type, data=data, seq=self._seq[request_id])
            )
        except asyncio.QueueFull:  # pragma: no cover - 队列无上限，理论不触发
            pass

    def close(self, request_id: str | None) -> None:
        """注销：推 None 让消费者结束迭代，并清理登记。"""
        if not request_id:
            return
        queue = self._queues.pop(request_id, None)
        self._seq.pop(request_id, None)
        if queue is not None:
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:  # pragma: no cover
                pass


# 全局单例：一个进程一张注册表（token 流是本进程内的，不跨进程）
stream_hub = StreamHub()
