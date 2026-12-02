"""P6 跨进程验收：进程被杀后，新进程能 resume 挂起的审批，且只执行一次副作用。

这是方案 P6 的原始验收判据（笔记「杀掉进程重启后，挂起的审批单能 resume
继续，且不会重复执行副作用工具」）。单进程测试（eval_p6.py）证明不了它：
checkpoint 若只存在内存里，单进程怎么跑都是绿的。

做法：
    ┌ 进程 A（--mode suspend）：跑到 interrupt 挂起 → 打印 thread_id/approval_id
    │                            → 进程**正常退出**（checkpoint 只在 PG 里）
    └ 进程 B（--mode resume） ：全新 Python 进程 → 用同一 thread_id
                                → agent.resume() 继续 → 工具执行
    工具每次真实执行都往计数文件追加一行，进程 B 事后读行数。

用法（由 run() 自动拉起两个子进程）：
    python scripts/eval_p6_cross.py
    python scripts/eval_p6_cross.py --mode suspend --thread-id X   # 手动分步
    python scripts/eval_p6_cross.py --mode resume  --thread-id X --approval-id N
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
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

COUNT_FILE = Path(os.getcwd()) / "backend" / "data" / ".eval" / "p6_cross_count.txt"
CONV_ID = 999202


class EvalState(TypedDict):
    conversation_id: int
    thread_id: str
    agent_name: str
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    approval_results: dict[str, bool]
    trace: dict[str, Any]


def install_file_counting_refund() -> None:
    """退款 handler 包一层：每次真实执行追加一行到计数文件（跨进程可见）。"""
    spec = tool_registry.get("request_refund")
    if spec is None:
        raise SystemExit("request_refund 未注册")
    original = spec.handler

    def counting(*args: Any, **kwargs: Any):
        COUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(COUNT_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"exec pid={os.getpid()}\n")
        return original(*args, **kwargs)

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
                title="[P6 跨进程验收]",
                source="eval_p6_cross",
                last_message_at=utcnow_naive(),
            )
        )
        await session.commit()


async def build_graph():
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


async def mode_suspend(thread_id: str) -> dict:
    """跑到挂起就退出：不 resume，进程结束后 checkpoint 只应存在于 PG。"""
    install_file_counting_refund()
    await ensure_conversation()
    graph = await build_graph()
    state = await graph.ainvoke(
        {
            "conversation_id": CONV_ID,
            "thread_id": thread_id,
            "agent_name": "after_sales",
            "tool_calls": [
                {
                    "name": "request_refund",
                    "arguments": {"order_id": "ORD20260607002", "reason": "跨进程验收"},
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
        return {"ok": False, "error": "未挂起"}
    value = getattr(interrupts[0], "value", {})
    return {
        "ok": True,
        "thread_id": thread_id,
        "approval_id": int(value["approval_id"]),
        "pid": os.getpid(),
    }


async def mode_resume(thread_id: str, approval_id: int, approved: bool) -> dict:
    """全新进程里 resume：能跑到 call_tools 说明 checkpoint 真的持久化了。"""
    install_file_counting_refund()
    await ensure_conversation()
    graph = await build_graph()
    state = await graph.ainvoke(
        Command(resume={"approved": approved, "approval_id": approval_id}),
        config={"configurable": {"thread_id": thread_id}},
    )
    results = state.get("tool_results") or []
    return {
        "ok": True,
        "pid": os.getpid(),
        "tool_results": [
            {"tool": r.get("tool"), "success": r.get("success")} for r in results
        ],
        "pending_approvals": len(state.get("__interrupt__") or []),
    }


async def approval_status(approval_id: int) -> str:
    async with async_session_factory() as session:
        row = (
            await session.execute(select(Approval).where(Approval.id == approval_id))
        ).scalar_one_or_none()
        return row.status if row else "missing"


def run_child(args: list[str]) -> dict:
    """拉起一个独立 Python 进程并取它的 JSON 结果。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.path.abspath("backend")
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", __file__, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    if proc.returncode != 0:
        raise SystemExit(
            f"子进程失败（args={args}, code={proc.returncode}）\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    # 子进程最后一行是结果 JSON（loguru/print 噪声都在前面）
    for line in reversed(proc.stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            return json.loads(line)
    raise SystemExit(f"子进程无结果输出：{proc.stdout}")


async def run_all() -> int:
    if COUNT_FILE.exists():
        COUNT_FILE.unlink()

    thread_id = f"p6_cross_{uuid.uuid4().hex[:8]}"
    print("=" * 68)
    print("[跨进程] 进程 A 挂起 → 退出 → 进程 B resume")

    print("\n① 进程 A：跑到 interrupt 后退出（不 resume）")
    a = run_child(["--mode", "suspend", "--thread-id", thread_id])
    print(f"  pid={a['pid']} thread_id={a['thread_id']} approval_id={a['approval_id']}")
    print(f"  进程 A 已退出；此刻执行计数 = {COUNT_FILE.read_text('utf-8').count('exec') if COUNT_FILE.exists() else 0}")
    if COUNT_FILE.exists() and COUNT_FILE.read_text("utf-8").strip():
        print("  [FAIL] 挂起阶段不应执行任何工具")
        return 1

    status_before = await approval_status(a["approval_id"])
    print(f"  审批单状态 = {status_before}（应为 pending）")
    if status_before != "pending":
        print("  [FAIL] 挂起后审批单应 pending")
        return 1

    print("\n② 进程 B：全新进程，按同一 thread_id resume 并批准")
    b = run_child(
        [
            "--mode",
            "resume",
            "--thread-id",
            thread_id,
            "--approval-id",
            str(a["approval_id"]),
            "--approve",
        ]
    )
    print(f"  pid={b['pid']}（与 A 不同 = {b['pid'] != a['pid']}）")
    print(f"  tool_results = {b['tool_results']}")

    lines = (
        COUNT_FILE.read_text("utf-8").strip().splitlines() if COUNT_FILE.exists() else []
    )
    print(f"  真实执行次数 = {len(lines)} 明细 = {lines}")
    status_after = await approval_status(a["approval_id"])
    print(f"  审批单状态 = {status_after}")

    ok = True
    if b["pid"] == a["pid"]:
        print("  [FAIL] 两个阶段必须在不同进程")
        ok = False
    if not b["tool_results"] or not b["tool_results"][0].get("success"):
        print("  [FAIL] resume 后工具应执行成功")
        ok = False
    if len(lines) != 1:
        print(f"  [FAIL] 应恰好执行 1 次，实际 {len(lines)}")
        ok = False
    if status_after != "approved":
        print("  [FAIL] 审批单应 approved")
        ok = False

    print("\n" + "=" * 68)
    print(
        "[ALL PASS] P6 跨进程：挂起进程退出后，新进程成功 resume 且副作用只执行一次"
        if ok
        else "[FAILED] 见上方失败项"
    )
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["suspend", "resume"])
    parser.add_argument("--thread-id")
    parser.add_argument("--approval-id", type=int)
    parser.add_argument("--approve", action="store_true")
    args = parser.parse_args()

    if args.mode == "suspend":
        result = asyncio.run(mode_suspend(args.thread_id))
    elif args.mode == "resume":
        result = asyncio.run(
            mode_resume(args.thread_id, args.approval_id, args.approve)
        )
    else:
        return asyncio.run(run_all())

    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
