"""审批 API（P6）：高风险工具执行前的挂起审批队列 + resume 驱动。

`interrupt()` 挂起后，审批单落 `approvals` 表（status=pending）。本 API 是
审批闭环的**唯一驱动方**——后台控制台（P9）只是调用它：

- GET  /api/v1/approvals?status=pending   审批队列列表
- POST /api/v1/approvals/{id}/approve     批准 → resume 挂起的图，继续执行工具
- POST /api/v1/approvals/{id}/reject      拒绝 → resume 但标记不执行，走降级话术

为什么 resume 必须在服务端做：LangGraph 的挂起现场存在 Postgres checkpoint
里，只有持有同一 thread_id 和同一张图的人能恢复它。控制台是另一个进程/语言，
不能自己拼 Command(resume=...)，所以由本服务按审批单上记录的
``agent_name`` 找到对应 agent 实例再 resume。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update

from app.harness.approval import set_approval_status
from app.models.database import Approval, Message, utcnow_naive
from app.models.engine import async_session_factory

router = APIRouter(tags=["approvals"])


def _agent_by_name(name: str):
    """按审批单记录的 agent_name 取图实例（resume 必须用建 checkpoint 的那张图）。"""
    if name == "during_sales":
        from app.agents.during_sales.agent import during_sales_agent

        return during_sales_agent
    if name == "pre_sales":
        from app.agents.pre_sales.agent import pre_sales_agent

        return pre_sales_agent
    from app.agents.after_sales.agent import after_sales_agent

    return after_sales_agent


def _interrupt_payloads(state: dict[str, Any]) -> list[dict[str, Any]]:
    """从 resume 后的 state 里取出仍挂起的审批项（可能还有第二条）。"""
    items: list[dict[str, Any]] = []
    for it in state.get("__interrupt__") or []:
        value = getattr(it, "value", None)
        if isinstance(value, dict):
            items.append(
                {
                    "tool": value.get("tool"),
                    "approval_id": value.get("approval_id"),
                    "display_name": value.get("display_name"),
                }
            )
    return items


async def _save_reply(conversation_id: int | None, content: str) -> None:
    """把 resume 后的最终回复补进会话记录（失败不影响审批结果）。"""
    if not conversation_id or not content:
        return
    try:
        async with async_session_factory() as session:
            session.add(Message(conversation_id=conversation_id, role="bot", content=content))
            await session.commit()
    except Exception as exc:  # pragma: no cover - 仅日志
        print(f"[db] Approval reply persist warning: {exc}")


@router.get("/approvals")
async def list_approvals(status: str = "pending") -> dict:
    """列出审批单，默认 pending；支持 status=approved/rejected/all。"""
    async with async_session_factory() as session:
        stmt = select(Approval).order_by(Approval.created_at.desc())
        if status and status != "all":
            stmt = stmt.where(Approval.status == status)
        rows = (await session.execute(stmt)).scalars().all()
        return {
            "approvals": [
                {
                    "id": a.id,
                    "conversation_id": a.conversation_id,
                    "thread_id": a.thread_id,
                    "agent_name": a.agent_name,
                    "tool_name": a.tool_name,
                    "args_json": a.args_json,
                    "reason": a.reason,
                    "status": a.status,
                    "created_at": str(a.created_at),
                }
                for a in rows
            ]
        }


async def _decide(approval_id: int, decision: str) -> dict:
    """批准/拒绝审批单并 resume 挂起的图。decision: approved|rejected"""
    if decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision 必须为 approved 或 rejected")

    async with async_session_factory() as session:
        row = (
            await session.execute(select(Approval).where(Approval.id == approval_id))
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="审批单不存在")
        if row.status != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"审批单状态为 {row.status}，只能审批 pending 状态",
            )

        # 原子认领：并发两个请求只有一个能把 pending 改掉，避免重复 resume
        claimed = await session.execute(
            update(Approval)
            .where(Approval.id == approval_id, Approval.status == "pending")
            .values(status=decision, decided_at=utcnow_naive())
        )
        await session.commit()
        if claimed.rowcount != 1:
            raise HTTPException(status_code=409, detail="审批单已被处理")

        # 出会话前取出 resume 需要的字段（session 关闭后属性可能过期）
        thread_id = row.thread_id
        agent_name = row.agent_name or "after_sales"
        conversation_id = row.conversation_id
        tool_name = row.tool_name

    agent = _agent_by_name(agent_name)
    try:
        state = await agent.resume(
            thread_id=thread_id,
            approval_id=approval_id,
            approved=(decision == "approved"),
        )
    except Exception as exc:
        # resume 失败：审批单退回 pending，否则会变成「已批准但图没跑」的悬挂单
        await set_approval_status(approval_id, "pending")
        raise HTTPException(status_code=500, detail=f"resume 挂起的图失败：{exc}")

    reply = state.get("final_response", "") or ""
    await _save_reply(conversation_id, reply)

    return {
        "id": approval_id,
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "tool_name": tool_name,
        "status": decision,
        "reply": reply,
        "handoff": state.get("handoff", False),
        "handoff_reason": state.get("handoff_reason", ""),
        # 一次工具批可能有多条高风险调用：resume 后仍挂起时返回下一条审批
        "pending_approvals": _interrupt_payloads(state),
    }


@router.post("/approvals/{approval_id}/approve")
async def approve_approval(approval_id: int) -> dict:
    """批准高风险工具执行：resume 挂起的图，继续执行该工具。"""
    return await _decide(approval_id, "approved")


@router.post("/approvals/{approval_id}/reject")
async def reject_approval(approval_id: int) -> dict:
    """拒绝高风险工具执行：resume 但标记不执行，Agent 走降级话术。"""
    return await _decide(approval_id, "rejected")
