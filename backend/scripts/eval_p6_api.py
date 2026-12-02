"""P6 API 验收：/approvals 列表 → approve → 服务端 resume。

单进程图测试证明不了 API 层的三件事，本脚本专测：
  ① approve 之后真的驱动了图（工具被执行），而不是只改了个 DB 状态；
  ② 重复 approve 返回 409，不会让副作用工具执行第二次；
  ③ reject 也会 resume，但工具不执行、走降级结果。

工程注意：全程只用一个事件循环（httpx.AsyncClient + ASGITransport）。
不要用同步 TestClient 混 `asyncio.run()`——那会让两个事件循环抢同一个
asyncpg 连接池，报 "cannot perform operation: another operation is in progress"。

用法：
    python scripts/eval_p6_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from typing import Any, TypedDict

sys.path.insert(0, os.path.join(os.getcwd(), "backend"))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import httpx
from langgraph.graph import END, StateGraph
from sqlalchemy import select

from app.agents.after_sales.agent import after_sales_agent
from app.harness.checkpointer import ensure_postgres_saver
from app.main import app
from app.models.database import Approval, Conversation, utcnow_naive
from app.models.engine import async_session_factory
from app.tools.registry import tool_registry

CONV_ID = 999203
EXEC = {"n": 0}


class S(TypedDict):
    conversation_id: int
    thread_id: str
    agent_name: str
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    approval_results: dict[str, bool]
    trace: dict[str, Any]


def install_counting_refund() -> None:
    """退款 handler 计数：验证「真的执行了」而不是「DB 状态变了」。"""
    spec = tool_registry.get("request_refund")
    if spec is None:
        raise SystemExit("request_refund 未注册")
    original = spec.handler

    def counting(*a: Any, **kw: Any):
        EXEC["n"] += 1
        return original(*a, **kw)

    spec.handler = counting


async def ensure_conversation() -> None:
    async with async_session_factory() as session:
        exists = (
            await session.execute(select(Conversation).where(Conversation.id == CONV_ID))
        ).scalar_one_or_none()
        if exists:
            return
        session.add(
            Conversation(
                id=CONV_ID,
                user_id=1,
                agent_id=None,
                title="[P6 API 验收]",
                source="eval_p6_api",
                last_message_at=utcnow_naive(),
            )
        )
        await session.commit()


async def build_agent_graph():
    """复用生产审批节点建图，供 after_sales.resume() 使用。"""
    wf = StateGraph(S)
    wf.add_node("prepare_approval", after_sales_agent._prepare_approval)
    wf.add_node("await_approval", after_sales_agent._await_approval)
    wf.add_node("call_tools", after_sales_agent._call_tools)
    wf.set_entry_point("prepare_approval")
    wf.add_edge("prepare_approval", "await_approval")
    wf.add_conditional_edges(
        "await_approval",
        after_sales_agent._after_await,
        {"wait": "await_approval", "tools": "call_tools"},
    )
    wf.add_edge("call_tools", END)
    return wf.compile(checkpointer=await ensure_postgres_saver())


async def prepare(thread_id: str) -> int:
    """跑一次挂起（模拟用户发起退款被拦下），返回 approval_id。"""
    after_sales_agent.graph = await build_agent_graph()
    state = await after_sales_agent.graph.ainvoke(
        {
            "conversation_id": CONV_ID,
            "thread_id": thread_id,
            "agent_name": "after_sales",
            "tool_calls": [
                {
                    "name": "request_refund",
                    "arguments": {"order_id": "ORD20260607002", "reason": "API 验收"},
                }
            ],
            "tool_results": [],
            "pending_approvals": [],
            "approval_results": {},
            "trace": {},
        },
        config={"configurable": {"thread_id": thread_id}},
    )
    interrupts = state.get("__interrupt__") or []
    if not interrupts:
        raise SystemExit("预置挂起失败：图没有 interrupt")
    return int(getattr(interrupts[0], "value", {})["approval_id"])


async def status_of(approval_id: int) -> str:
    async with async_session_factory() as session:
        row = (
            await session.execute(select(Approval).where(Approval.id == approval_id))
        ).scalar_one_or_none()
        return row.status if row else "missing"


async def run() -> int:
    install_counting_refund()
    await ensure_conversation()
    ok = True

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # ── ① 队列可见 → approve 真驱动执行 ──────────────────────────
        print("=" * 68)
        print("[①] 挂起单在队列里 → approve → 服务端 resume 执行工具")
        tid = f"p6api_{uuid.uuid4().hex[:8]}"
        EXEC["n"] = 0
        aid = await prepare(tid)

        r = await client.get("/api/v1/approvals", params={"status": "pending"})
        ids = [a["id"] for a in r.json()["approvals"]]
        print(f"  GET /approvals?status=pending → {len(ids)} 条，含 {aid}: {aid in ids}")
        if aid not in ids:
            print("  [FAIL] 挂起单未出现在审批队列")
            ok = False

        r = await client.post(f"/api/v1/approvals/{aid}/approve")
        body = r.json()
        print(
            f"  POST approve → {r.status_code} status={body.get('status')} "
            f"工具执行={EXEC['n']} 次"
        )
        if r.status_code != 200:
            print(f"  [FAIL] approve 应 200，实际 {r.status_code} {body}")
            ok = False
        if EXEC["n"] != 1:
            print(f"  [FAIL] approve 必须真驱动图执行工具（期望 1，实际 {EXEC['n']}）")
            ok = False
        if await status_of(aid) != "approved":
            print("  [FAIL] 审批单应 approved")
            ok = False

        # ── ② 重复 approve → 409 且不重复执行 ────────────────────────
        print("\n[②] 重复 approve → 409，不重复执行副作用")
        before = EXEC["n"]
        r2 = await client.post(f"/api/v1/approvals/{aid}/approve")
        after = EXEC["n"]
        print(f"  第二次 approve → {r2.status_code}；执行次数 {before} → {after}")
        if r2.status_code != 409:
            print(f"  [FAIL] 重复审批应 409，实际 {r2.status_code}")
            ok = False
        if after != before:
            print("  [FAIL] 重复 approve 又执行了一次（重复退款风险）")
            ok = False

        # ── ③ reject：resume 但工具不执行 ────────────────────────────
        print("\n[③] reject → 200 且工具不执行，单为 rejected")
        tid2 = f"p6apir_{uuid.uuid4().hex[:8]}"
        EXEC["n"] = 0
        aid2 = await prepare(tid2)
        r3 = await client.post(f"/api/v1/approvals/{aid2}/reject")
        print(
            f"  POST reject → {r3.status_code} status={r3.json().get('status')} "
            f"工具执行={EXEC['n']} 次"
        )
        if r3.status_code != 200 or EXEC["n"] != 0:
            print("  [FAIL] reject 应 200 且不执行工具")
            ok = False
        if await status_of(aid2) != "rejected":
            print("  [FAIL] 审批单应 rejected")
            ok = False

    print("\n" + "=" * 68)
    print(
        "[ALL PASS] P6 审批 API：approve 真驱动 resume、重复 409、reject 不执行"
        if ok
        else "[FAILED] 见上方失败项"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
