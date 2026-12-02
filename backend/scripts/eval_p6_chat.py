"""P6 chat 验收：高风险调用触发审批时，/chat 返回待审批提示而不是空回复。

补的是旧实现的致命缺口：LangGraph 的 interrupt() 不抛异常而是把挂起信息放进
返回值 __interrupt__，旧代码直接取 state["final_response"]（此时是空串）落库，
用户收到一条空白消息，且完全没有「已转审批」的提示。

做法：把 after_sales 的 decide_tools 换成固定要退款的桩（绕开 LLM 路由与门控），
然后调真实的 /api/v1/chat，断言 ①reply 非空且含审批字样 ②handoff_reason 为
pending_approval ③trace 里带着 approval_id ④库里没有空消息。

用法：
    python scripts/eval_p6_chat.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

sys.path.insert(0, os.path.join(os.getcwd(), "backend"))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import httpx
from sqlalchemy import select

from app.agents import after_sales as after_mod
from app.agents.after_sales import agent as agent_mod
from app.main import app
from app.models.database import Message
from app.models.engine import async_session_factory


async def stub_decide_tools(self, state):
    """固定返回一次退款调用（绕开 LLM 决策，专注测审批链路）。"""
    state["tool_calls"] = [
        {
            "name": "request_refund",
            "arguments": {"order_id": "ORD20260607002", "reason": "chat 验收"},
        }
    ]
    return state


async def stub_retrieve(self, state):
    """跳过检索（不需要真实证据即视为放行，门控另有用例覆盖）。"""
    state["retrieved_docs"] = [
        {
            "id": "x",
            "content": "七天无理由退货规则……",
            "score": 0.9,
            "source": "after_sales / 退换货政策",
            "db_chunk_id": 1,
            "document_id": 1,
        }
    ]
    return state


async def stub_gate(self, state):
    """门控放行（避免本用例被门控拒答干扰）。"""
    return state


async def stub_route(intent):
    return agent_mod.after_sales_agent


async def main() -> int:
    # 猴子补丁：只替换节点行为，审批链路本身仍是生产代码
    orig = (
        agent_mod.after_sales_agent.__class__._decide_tools,
        agent_mod.after_sales_agent.__class__._retrieve,
        agent_mod.after_sales_agent.__class__._gate,
    )
    agent_mod.after_sales_agent.__class__._decide_tools = stub_decide_tools
    agent_mod.after_sales_agent.__class__._retrieve = stub_retrieve
    agent_mod.after_sales_agent.__class__._gate = stub_gate

    import app.agents.router as router_mod

    orig_route = router_mod.route_to_agent
    orig_classify = router_mod.classify_intent

    def fake_classify(q: str):
        return router_mod.IntentResult(
            intent_name="check_logistics",
            target_agent="after_sales",
            confidence=0.99,
            classifier="llm",
            decision="route",
        )

    router_mod.route_to_agent = lambda intent: agent_mod.after_sales_agent
    router_mod.classify_intent = fake_classify
    # chat.py 是 `from app.agents.router import classify_intent` 的绑定，需同步替换
    import app.api.chat as chat_mod

    chat_mod.classify_intent = fake_classify
    chat_mod.route_to_agent = lambda intent: agent_mod.after_sales_agent

    ok = True
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            print("=" * 68)
            print("[chat] 用户请求退款 → 图挂起 → 返回待审批提示")
            r = await client.post(
                "/api/v1/chat",
                json={
                    # 首轮用户不知道会话 id，传 0；chat 应先建会话再用真实 id
                    # 作 thread_id（P6 修正点）。
                    "conversation_id": 0,
                    "message": "订单 ORD20260607002 我要退款",
                    "user_id": "p6_chat_eval",
                },
            )
            body = r.json()
            print(f"  HTTP {r.status_code}")
            print(f"  reply = {body.get('reply')!r}")
            print(f"  handoff = {body.get('handoff')} / reason = {body.get('handoff_reason')}")
            print(f"  trace.pending_approval = {(body.get('trace') or {}).get('pending_approval')}")

            reply = (body.get("reply") or "").strip()
            if r.status_code != 200:
                print("  [FAIL] /chat 应 200")
                ok = False
            if not reply:
                print("  [FAIL] reply 为空——用户会看到空白消息（旧实现的 bug）")
                ok = False
            if "审批" not in reply:
                print("  [FAIL] reply 未提示已提交审批")
                ok = False
            if body.get("handoff_reason") != "pending_approval":
                print("  [FAIL] handoff_reason 应为 pending_approval")
                ok = False
            if not (body.get("trace") or {}).get("pending_approval"):
                print("  [FAIL] trace 未带出 approval_id")
                ok = False

            # 库里不应有空 bot 消息
            conv_id = body.get("conversation_id")
            async with async_session_factory() as session:
                rows = (
                    await session.execute(
                        select(Message).where(Message.conversation_id == conv_id)
                    )
                ).scalars().all()
                empty_bot = [m.id for m in rows if m.role == "bot" and not (m.content or "").strip()]
                print(f"  会话 {conv_id} 消息数 = {len(rows)}；空 bot 消息 = {empty_bot}")
                if empty_bot:
                    print("  [FAIL] 不应落空 bot 消息")
                    ok = False

            print("\n" + "=" * 68)
            print(
                "[ALL PASS] P6 chat：挂起时返回审批提示、无空回复、trace 可追"
                if ok
                else "[FAILED] 见上方失败项"
            )
    finally:
        (
            agent_mod.after_sales_agent.__class__._decide_tools,
            agent_mod.after_sales_agent.__class__._retrieve,
            agent_mod.after_sales_agent.__class__._gate,
        ) = orig
        router_mod.route_to_agent = orig_route
        router_mod.classify_intent = orig_classify

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
