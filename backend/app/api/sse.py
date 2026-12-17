"""SSE 流式端点（P7）：真 token 流 + 可归类事件。

为什么不用 WebSocket：
    WS 要自己维护心跳、重连、反代穿透；SSE 是标准 HTTP，天然支持
    ``Last-Event-ID`` 断线续传，且能被 nginx 直接反代（关掉 buffering 即可）。
    widget 侧的 WS 保留不动（兼容既有前端），流式主路径走这里。

事件顺序（一次正常回答）：
    status(generating) → status(first_token, 带 ttft_token_ms)
      → token × N → citation → done

命中高风险工具时（P6 审批）：
    status(generating) → needs_approval → done

为什么用量/耗时写在 done 里：
    TTFT 两个数（首状态帧 / 首 token）与总时长必须分开报，混成一个数
    会被追问打穿——这也是方案里点名的纪律。
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.agents.router import CLARIFY_PROMPT, HANDOFF_PROMPT, classify_intent, route_to_agent
from app.core.security import content_safety, mask_sensitive
from app.harness.streaming import (
    EVENT_CITATION,
    EVENT_DONE,
    EVENT_ERROR,
    EVENT_HANDOFF,
    EVENT_NEEDS_APPROVAL,
    EVENT_STATUS,
    EVENT_TOKEN,
    stream_hub,
)
from app.models.database import Conversation, User, utcnow_naive
from app.models.engine import async_session_factory
from app.schemas.chat import ChatRequest

router = APIRouter(tags=["sse"])

# 心跳间隔：反代会把长时间无输出的连接断掉，定期发注释帧保活
_HEARTBEAT_SECONDS = 15.0


async def _ensure_conversation(req: ChatRequest) -> int:
    """确保会话存在，返回真实 conversation_id（同时作为 thread_id）。

    与 /chat 同款逻辑：approvals.conversation_id 是外键，且 LangGraph 按
    thread_id 定位挂起现场，所以必须用真实 id 而非请求里可能为 0 的值。
    """
    async with async_session_factory() as session:
        from sqlalchemy import select

        if req.conversation_id:
            exists = (
                await session.execute(
                    select(Conversation).where(Conversation.id == req.conversation_id)
                )
            ).scalar_one_or_none()
            if exists:
                return exists.id

        user = (
            await session.execute(
                select(User).where(User.external_id == req.user_id).limit(1)
            )
        ).scalar_one_or_none()
        if user is None:
            user = User(external_id=req.user_id, nickname=req.user_id, phone="")
            session.add(user)
            await session.flush()

        conv = Conversation(
            user_id=user.id,
            agent_id=None,
            title=None,
            source="sse",
            last_message_at=utcnow_naive(),
        )
        session.add(conv)
        await session.commit()
        await session.refresh(conv)
        return conv.id


def _sse_frame(event: str, data: dict[str, Any], seq: int) -> str:
    import json

    return f"id: {seq}\nevent: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    """流式回答。返回 text/event-stream。"""

    async def event_source() -> AsyncIterator[str]:
        request_id = uuid.uuid4().hex
        queue = stream_hub.open(request_id)
        t_start = time.monotonic()
        seq = 0
        conv_id = 0
        final_state: dict[str, Any] = {}

        def frame(event: str, data: dict[str, Any]) -> str:
            nonlocal seq
            seq += 1
            return _sse_frame(event, data, seq)

        try:
            # ── 前置：脱敏 + 内容安全 + 意图三档（P6） ──────────────
            clean_msg = mask_sensitive(req.message)
            safety = content_safety.check(clean_msg)
            if not safety.passed:
                yield frame(
                    EVENT_ERROR,
                    {
                        "code": "content_blocked",
                        "message": content_safety.block_message(safety.severity, safety.action),
                    },
                )
                return

            intent = classify_intent(clean_msg)
            # 首个状态帧：让用户立刻知道「系统收到了」（TTFT 的那个「快」）
            yield frame(
                EVENT_STATUS,
                {
                    "phase": "intent",
                    "intent": intent.intent_name,
                    "agent": intent.target_agent,
                    "confidence": intent.confidence,
                    "decision": intent.decision,
                    "ttft_status_ms": int((time.monotonic() - t_start) * 1000),
                },
            )

            if intent.decision == "clarify":
                yield frame(EVENT_TOKEN, {"content": CLARIFY_PROMPT})
                yield frame(EVENT_DONE, {"reply": CLARIFY_PROMPT, "decision": "clarify"})
                return
            if intent.decision == "handoff":
                yield frame(EVENT_HANDOFF, {"reason": "low_confidence", "message": HANDOFF_PROMPT})
                yield frame(EVENT_DONE, {"reply": HANDOFF_PROMPT, "decision": "handoff"})
                return

            conv_id = await _ensure_conversation(req)
            agent = route_to_agent(intent)

            # ── 跑图（后台 task）：图内推事件，这里收 ──────────────
            task = asyncio.create_task(
                agent.run(
                    conversation_id=conv_id,
                    user_query=clean_msg,
                    thread_id=str(conv_id),
                    request_id=request_id,
                    page_context=req.context,
                )
            )

            while True:
                if await request.is_disconnected():
                    task.cancel()
                    break
                # 图跑完且队列已空即收尾。
                # 这里必须同时看 task.done()：关闭队列的 close() 在 finally 里
                # 调用，而 finally 要等本循环退出——只等 sentinel 会互相等死，
                # 表现为无限发心跳、请求永不结束。
                if task.done() and queue.empty():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # SSE 注释帧，不发事件
                    continue
                if item is None:
                    break
                yield item.to_sse()

            final_state = await task

            # ── 收尾：审批挂起 or 正常完成 ──────────────────────────
            interrupts = final_state.get("__interrupt__") or []
            if interrupts:
                value = getattr(interrupts[0], "value", None) or {}
                notice = (
                    "这笔操作需要人工审核后才能执行，已为您提交审批。"
                    "审批通过后会继续处理并回复您。"
                )
                yield frame(
                    EVENT_NEEDS_APPROVAL,
                    {
                        "approval_id": value.get("approval_id") if isinstance(value, dict) else None,
                        "tool": value.get("tool") if isinstance(value, dict) else None,
                        "message": notice,
                    },
                )
                yield frame(
                    EVENT_DONE,
                    {
                        "reply": notice,
                        "conversation_id": conv_id,
                        "handoff": True,
                        "handoff_reason": "pending_approval",
                    },
                )
                return

            trace = final_state.get("trace") or {}
            # 引用：让前端能展示「答案依据」
            for ch in trace.get("retrieval_chunks") or []:
                yield frame(
                    EVENT_CITATION,
                    {
                        "chunk_id": ch.get("chunk_id"),
                        "score": ch.get("score"),
                        "rank": ch.get("rank_position"),
                    },
                )

            yield frame(
                EVENT_DONE,
                {
                    "reply": final_state.get("final_response", ""),
                    "conversation_id": conv_id,
                    "handoff": final_state.get("handoff", False),
                    "handoff_reason": final_state.get("handoff_reason", ""),
                    "gate": {
                        "decision": trace.get("gate_decision"),
                        "score": trace.get("gate_score"),
                    },
                    "timing": {
                        "total_ms": int((time.monotonic() - t_start) * 1000),
                        "generation_ms": trace.get("generation_ms"),
                        "retrieval_ms": trace.get("retrieval_ms"),
                        "gate_ms": trace.get("gate_ms"),
                    },
                    "tokens": {
                        "prompt": trace.get("prompt_tokens"),
                        "completion": trace.get("completion_tokens"),
                    },
                },
            )
        except asyncio.CancelledError:  # 客户端断开
            raise
        except Exception as exc:  # 兜底：不让异常穿透成断流
            yield frame(EVENT_ERROR, {"code": "agent_error", "message": str(exc)})
        finally:
            stream_hub.close(request_id)

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # 关掉 nginx 缓冲，否则 token 会被攒成一坨下发（真流式变假流式）
            "X-Accel-Buffering": "no",
        },
    )
