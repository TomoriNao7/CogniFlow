"""高风险工具幂等（P7）：同一张审批单只允许执行一次。

为什么必须有：
    退款是**真金白银**的副作用操作。三条路径都能让同一个退款被执行两次：
      1. 用户重复点击 / 前端重试 → 两个 HTTP 请求各跑一遍图；
      2. ``retry_with_backoff`` 把网络抖动判成可重试 → 同一笔再执行一次
         （方案点名的硬 bug，见 ``core/resilience.py``）；
      3. 流式断线重连 → SSE 客户端重发，再跑一遍。

为什么键用 approval_id 而不是请求体哈希：
    语义上要表达的是「**这张审批单只允许执行一次**」，而不是「这个请求体只
    处理一次」。用户改个退款理由重发，请求体变了，但**仍然不该退第二笔**；
    用 approval_id 恰好覆盖这种情况。

实现选择：
    落一张 ``tool_idempotency`` 表而不是 Redis——幂等是**资金安全**约束，
    需要持久、可审计（谁在什么时候执行了哪一笔）。Redis 挂了不该导致能重复
    退款。Redis 可用时它会自然成为 PG 前面的一层读缓存，但不是唯一依据。
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select

from app.models.database import ToolIdempotency, utcnow_naive
from app.models.engine import async_session_factory


def make_key(thread_id: str, approval_id: int | None, tool_name: str) -> str:
    """构造幂等键：thread + 审批单 + 工具名。

    没有 approval_id 时退化为 ``thread:tool``——仍能防住「同一会话同一工具
    连着执行两次」，只是粒度粗一点（不同轮次的同工具调用会被视作同一笔）。
    """
    if approval_id is None:
        return f"{thread_id}:0:{tool_name}"
    return f"{thread_id}:{approval_id}:{tool_name}"


async def get_cached_result(key: str) -> dict[str, Any] | None:
    """查已执行记录；命中则返回上次的结果（调用方不再执行工具）。"""
    async with async_session_factory() as session:
        row = (
            await session.execute(
                select(ToolIdempotency).where(ToolIdempotency.idem_key == key)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        try:
            return json.loads(row.result_json)
        except (TypeError, ValueError):
            return {"raw": row.result_json}


async def save_result(key: str, tool_name: str, result: dict[str, Any]) -> None:
    """把执行结果写回占位记录（UPDATE，不是 INSERT）。

    为什么必须 UPDATE：``begin()`` 已经插过一行占位（pending）。若这里再
    INSERT 一条同键记录，会被唯一约束打回 IntegrityError，最终库里只剩
    ``{"status":"pending"}``——第二次调用读到的缓存永远是「处理中」，
    真正的结果等于没存。这是实测踩到的坑。
    """
    from sqlalchemy import update

    async with async_session_factory() as session:
        await session.execute(
            update(ToolIdempotency)
            .where(ToolIdempotency.idem_key == key)
            .values(result_json=json.dumps(result, ensure_ascii=False, default=str))
        )
        await session.commit()


async def delete(key: str) -> None:
    """删除占位记录（执行失败时调用，避免把失败永久缓存）。"""
    from sqlalchemy import delete as sql_delete

    async with async_session_factory() as session:
        await session.execute(
            sql_delete(ToolIdempotency).where(ToolIdempotency.idem_key == key)
        )
        await session.commit()


async def begin(key: str, tool_name: str) -> bool:
    """抢占式登记（占位）。返回 True 表示本次是首个执行者。

    用 ``pending`` 状态占位，避免「执行中」的窗口里第二个请求也看到无记录
    而重复执行。执行完成后由 ``save_result`` 覆盖成最终结果。
    """
    from sqlalchemy.exc import IntegrityError

    async with async_session_factory() as session:
        session.add(
            ToolIdempotency(
                idem_key=key,
                tool_name=tool_name,
                result_json=json.dumps({"status": "pending"}),
                created_at=utcnow_naive(),
            )
        )
        try:
            await session.commit()
            return True
        except IntegrityError:
            await session.rollback()
            return False
