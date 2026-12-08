"""高风险工具执行 + 幂等（P7）：三 agent 共用，避免各写一遍。

调用点（``_call_tools`` 里，审批已通过之后）：

    executed, cached = await run_idempotent_tool(
        thread_id=state["thread_id"],
        approval_id=approval_id_of(state, idx),
        tool_name=tc["name"],
        invoke=lambda: retry_with_backoff(...),
    )

为什么幂等放在「审批之后、执行之前」：
    审批之前还没有 approval_id，拿不到稳定的幂等键；而审批之后如果先执行
    再登记，并发下两个请求会都执行了才去抢唯一键——那时退款已经发生了。
    所以用 ``begin()`` **先占位**再执行：抢不到占位的请求直接读上次结果。
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from app.core import idempotency


async def run_idempotent_tool(
    *,
    thread_id: str,
    approval_id: int | None,
    tool_name: str,
    invoke: Callable[[], Awaitable[Any]],
) -> tuple[Any, bool]:
    """执行一次工具，返回 (结果, 是否命中幂等缓存)。

    第一个调用者抢到占位并真正执行；后到的调用者拿到上次结果、不再执行。
    执行抛异常时**释放占位**（把 pending 记录删掉），否则失败会被永久缓存，
    用户重试永远拿不到真实结果。
    """
    key = idempotency.make_key(thread_id, approval_id, tool_name)

    won = await idempotency.begin(key, tool_name)
    if not won:
        cached = await idempotency.get_cached_result(key)
        if cached and cached.get("status") == "pending":
            # 另一个请求正在执行中：不重复执行，也不谎报成功
            return (
                {
                    "success": False,
                    "error": "同一操作正在处理中，请勿重复提交",
                    "idempotent_inflight": True,
                },
                True,
            )
        return cached, True

    try:
        result = await invoke()
    except Exception:
        await idempotency.delete(key)
        raise

    # 落到幂等表：下次同键直接返回它
    payload = {
        "success": bool(getattr(result, "success", False)),
        "data": getattr(result, "data", None),
        "error": getattr(result, "error", None),
    }
    await idempotency.save_result(key, tool_name, payload)
    return result, False


def approval_id_of(state: dict[str, Any], index: int) -> int | None:
    """按工具调用下标找对应审批单 id（无审批单返回 None）。"""
    for item in state.get("pending_approvals") or []:
        if item.get("index") == index:
            return item.get("approval_id")
    return None
