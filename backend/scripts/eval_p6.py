"""P6 审批闭环验收：用**生产节点**验证挂起 → 审批 → resume 不重复执行。

与旧版的最小复刻图不同，本脚本直接复用 after_sales agent 的
``_prepare_approval`` / ``_await_approval`` / ``_call_tools`` 与条件边
``_after_await``，只把 ``decide_tools`` 换成固定 tool_calls（绕开 LLM 与门控），
因此测的是线上真正会跑的那段代码。

验证项：
  ① 高风险工具先建单并挂起（返回 __interrupt__，approvals 落 pending）
  ② 批准 resume → 工具执行**一次**，审批单 approved
  ③ 拒绝 resume → 工具不执行，走降级结果，审批单 rejected
  ④ 一次工具批含**两个**高风险调用 → 逐个审批，各自只执行一次
     （旧实现在 resume 时会重跑节点导致第一个被再执行一次，本项专防该回归）

用法：
    python scripts/eval_p6.py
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

from langgraph.graph import END, StateGraph
from langgraph.types import Command
from sqlalchemy import select

from app.agents.after_sales.agent import after_sales_agent
from app.harness.checkpointer import ensure_postgres_saver
from app.models.database import Approval, Conversation, utcnow_naive
from app.models.engine import async_session_factory
from app.tools.registry import tool_registry


class EvalState(TypedDict):
    conversation_id: int
    thread_id: str
    agent_name: str
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    approval_results: dict[str, bool]
    trace: dict[str, Any]


# 工具执行计数器：验证「执行了几次」而不是「是否执行」
EXEC_COUNT: dict[str, int] = {}


def _install_counting_refund() -> None:
    """把 request_refund 的 handler 换成会计数的包装（不改业务实现）。"""
    spec = tool_registry.get("request_refund")
    if spec is None:
        raise SystemExit("request_refund 未注册")
    original = spec.handler

    def counting(*args: Any, **kwargs: Any):
        EXEC_COUNT["request_refund"] = EXEC_COUNT.get("request_refund", 0) + 1
        return original(*args, **kwargs)

    spec.handler = counting


async def ensure_conversation(conv_id: int) -> None:
    """造一条真实会话行（approvals.conversation_id 是外键）。"""
    async with async_session_factory() as session:
        exists = (
            await session.execute(select(Conversation).where(Conversation.id == conv_id))
        ).scalar_one_or_none()
        if exists:
            return
        session.add(
            Conversation(
                id=conv_id,
                user_id=1,
                agent_id=None,
                title="[P6 验收]",
                source="eval_p6",
                last_message_at=utcnow_naive(),
            )
        )
        await session.commit()


async def build_graph():
    """用生产节点组一张只含「审批 + 执行」的图（decide_tools 由固定输入替代）。"""
    wf = StateGraph(EvalState)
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


def initial_state(tid: str, conv_id: int, tool_calls: list[dict]) -> EvalState:
    return {
        "conversation_id": conv_id,
        "thread_id": tid,
        "agent_name": "after_sales",
        "tool_calls": tool_calls,
        "tool_results": [],
        "pending_approvals": [],
        "approval_results": {},
        "trace": {},
    }


async def pending_ids(thread_id: str) -> list[int]:
    async with async_session_factory() as session:
        rows = (
            await session.execute(
                select(Approval).where(
                    Approval.thread_id == thread_id, Approval.status == "pending"
                )
            )
        ).scalars().all()
        return [r.id for r in rows]


async def approval_status(approval_id: int) -> str:
    async with async_session_factory() as session:
        row = (
            await session.execute(select(Approval).where(Approval.id == approval_id))
        ).scalar_one_or_none()
        return row.status if row else "missing"


def first_interrupt_approval_id(state: dict) -> int:
    value = getattr(state["__interrupt__"][0], "value", {})
    return int(value["approval_id"])


async def main() -> int:
    _install_counting_refund()
    graph = await build_graph()
    conv_id = 999201
    await ensure_conversation(conv_id)

    refund_call = {
        "name": "request_refund",
        "arguments": {"order_id": "ORD20260607002", "reason": "质量问题"},
    }
    ok = True

    # ── ① 批准路径 ────────────────────────────────────────────────
    print("=" * 68)
    print("[①] 批准：挂起 → resume → 执行一次")
    tid = f"p6_ok_{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    EXEC_COUNT.clear()

    state = await graph.ainvoke(initial_state(tid, conv_id, [refund_call]), config=cfg)
    interrupts = state.get("__interrupt__") or []
    print(f"  __interrupt__ = {len(interrupts)}")
    if not interrupts:
        print("  [FAIL] 未挂起")
        return 1
    aid = first_interrupt_approval_id(state)
    pend = await pending_ids(tid)
    print(f"  审批单 {aid} 状态 = {await approval_status(aid)}；该 thread pending 数 = {len(pend)}")
    if await approval_status(aid) != "pending" or len(pend) != 1:
        print("  [FAIL] 挂起后应恰有 1 张 pending 单")
        ok = False

    state = await graph.ainvoke(
        Command(resume={"approved": True, "approval_id": aid}), config=cfg
    )
    exec_n = EXEC_COUNT.get("request_refund", 0)
    results = state.get("tool_results") or []
    print(f"  工具执行次数 = {exec_n}；审批单状态 = {await approval_status(aid)}")
    print(f"  tool_results[0].success = {results[0]['success'] if results else 'N/A'}")
    if exec_n != 1 or await approval_status(aid) != "approved":
        print("  [FAIL] 批准后应执行恰 1 次且单为 approved")
        ok = False
    if len(await pending_ids(tid)) != 0:
        print("  [FAIL] 批准后不应残留 pending 单")
        ok = False
    if ok:
        print("  [PASS] ① 批准路径正确")

    # ── ② 拒绝路径 ────────────────────────────────────────────────
    print("\n[②] 拒绝：挂起 → resume(rejected) → 不执行")
    tid = f"p6_rej_{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    EXEC_COUNT.clear()

    state = await graph.ainvoke(initial_state(tid, conv_id, [refund_call]), config=cfg)
    aid = first_interrupt_approval_id(state)
    state = await graph.ainvoke(
        Command(resume={"approved": False, "approval_id": aid}), config=cfg
    )
    results = state.get("tool_results") or []
    exec_n = EXEC_COUNT.get("request_refund", 0)
    print(f"  工具执行次数 = {exec_n}；审批单状态 = {await approval_status(aid)}")
    print(f"  rejected_by_approval = {results[0].get('rejected_by_approval') if results else 'N/A'}")
    if exec_n != 0:
        print("  [FAIL] 拒绝后工具不应执行")
        ok = False
    if await approval_status(aid) != "rejected":
        print("  [FAIL] 审批单应为 rejected")
        ok = False
    if not results or not results[0].get("rejected_by_approval"):
        print("  [FAIL] 应返回降级结果")
        ok = False
    if ok:
        print("  [PASS] ② 拒绝路径正确")

    # ── ③ 同一批两个高风险调用：逐个审批，各执行一次 ───────────────
    print("\n[③] 双审批：同批两个 request_refund，逐个批准，各执行一次")
    tid = f"p6_two_{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    EXEC_COUNT.clear()
    two_calls = [
        {"name": "request_refund", "arguments": {"order_id": "ORD20260607002", "reason": "第一笔"}},
        {"name": "request_refund", "arguments": {"order_id": "ORD20260607002", "reason": "第二笔"}},
    ]

    state = await graph.ainvoke(initial_state(tid, conv_id, two_calls), config=cfg)
    first_aid = first_interrupt_approval_id(state)
    print(f"  首次挂起 approval_id = {first_aid}；pending 数 = {len(await pending_ids(tid))}")

    state = await graph.ainvoke(
        Command(resume={"approved": True, "approval_id": first_aid}), config=cfg
    )
    still = state.get("__interrupt__") or []
    print(f"  批准第一条后仍有挂起 = {len(still)}；已执行次数 = {EXEC_COUNT.get('request_refund', 0)}")
    if not still:
        print("  [FAIL] 应继续挂起等待第二条审批")
        ok = False
    else:
        second_aid = first_interrupt_approval_id(state)
        state = await graph.ainvoke(
            Command(resume={"approved": True, "approval_id": second_aid}), config=cfg
        )
        exec_n = EXEC_COUNT.get("request_refund", 0)
        print(f"  批准第二条后执行次数 = {exec_n}")
        if exec_n != 2:
            print(f"  [FAIL] 两笔各执行一次应为 2，实际 {exec_n}（>2 即重复退款）")
            ok = False
        else:
            print("  [PASS] ③ 逐个审批、各执行一次（无重复执行）")

        for aid in (first_aid, second_aid):
            if await approval_status(aid) != "approved":
                print(f"  [FAIL] 审批单 {aid} 应为 approved")
                ok = False

    print("\n" + "=" * 68)
    print("[ALL PASS] P6 审批闭环（生产节点）" if ok else "[FAILED] 见上方失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
