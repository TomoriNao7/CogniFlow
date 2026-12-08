"""Widget 长连接 WebSocket 端点。

真流式走 SSE（``/api/v1/chat/stream``）；本端点保留给既有 widget，只推
最终结果与状态帧，**不再**用「完整回复切片 + sleep」伪造流式——那是把已经
算完的结果慢放，用户感知的 TTFT 等于整段生成耗时，测它没有意义。

P6 遗留修复（两处，之前都是致命的）：
  1. ``agent.run()`` 没传 ``thread_id``：审批挂起现场按 conversation_id 存，
     resume 也要按它找，不传就永远恢复不了。
  2. 没处理 ``__interrupt__``：此版本 interrupt 不抛异常而是写进返回值，
     旧代码直接取 ``final_response``（此时为空串），用户收到一条空白消息。
"""

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.agents.router import (
    CLARIFY_PROMPT,
    HANDOFF_PROMPT,
    classify_intent,
    route_to_agent,
)
from app.core.security import content_safety, mask_sensitive

router = APIRouter(tags=["websocket"])


@router.websocket("/chat")
async def websocket_chat(ws: WebSocket) -> None:
    await ws.accept()

    conversation_id = 1  # 生产环境从鉴权/握手拿
    failure_count = 0

    try:
        while True:
            raw = await ws.receive_text()

            try:
                data = json.loads(raw)
                user_message = data.get("message", "")
                conversation_id = data.get("conversation_id", conversation_id)
            except json.JSONDecodeError:
                user_message = raw

            if not user_message.strip():
                continue

            # 脱敏 + 安全检查
            clean_msg = mask_sensitive(user_message)
            safety = content_safety.check(clean_msg)
            if not safety.passed:
                await ws.send_json({
                    "type": "reply",
                    "content": content_safety.block_message(safety.severity, safety.action),
                    "done": True,
                })
                continue

            # 意图识别
            intent = classify_intent(clean_msg)
            agent = route_to_agent(intent)

            await ws.send_json({
                "type": "intent",
                "intent": intent.intent_name,
                "target_agent": intent.target_agent,
                "confidence": intent.confidence,
                "classifier": intent.classifier,
                "decision": intent.decision,
            })

            # P6 三档：低置信不硬路由（与 /chat、/chat/stream 对齐）
            if intent.decision == "clarify":
                await ws.send_json({
                    "type": "reply",
                    "content": CLARIFY_PROMPT,
                    "done": True,
                })
                continue
            if intent.decision == "handoff":
                await ws.send_json({
                    "type": "handoff",
                    "reason": "low_confidence",
                    "message": HANDOFF_PROMPT,
                })
                continue

            try:
                state = await agent.run(
                    conversation_id=conversation_id,
                    user_query=clean_msg,
                    thread_id=str(conversation_id),
                )
            except Exception:
                failure_count += 1
                if failure_count >= 3:
                    await ws.send_json({
                        "type": "handoff",
                        "reason": "agent_failure",
                        "message": "抱歉，我暂时无法处理，正在为您转接人工客服...",
                    })
                    await ws.close()
                    return
                await ws.send_json({
                    "type": "reply",
                    "content": "抱歉，出了点问题，请稍后重试。",
                    "done": True,
                })
                continue

            failure_count = 0  # 成功则清零

            # 命中高风险工具：图已挂起等审批，告知用户而不是回空
            interrupts = state.get("__interrupt__") or []
            if interrupts:
                value = getattr(interrupts[0], "value", None) or {}
                await ws.send_json({
                    "type": "needs_approval",
                    "approval_id": value.get("approval_id") if isinstance(value, dict) else None,
                    "tool": value.get("tool") if isinstance(value, dict) else None,
                    "message": (
                        "这笔操作需要人工审核后才能执行，已为您提交审批。"
                        "审批通过后会继续处理并回复您。"
                    ),
                    "done": True,
                })
                continue

            await ws.send_json({
                "type": "reply",
                "content": state["final_response"],
                "trace": state.get("trace"),
                "done": True,
            })

    except WebSocketDisconnect:
        pass  # 客户端断开
