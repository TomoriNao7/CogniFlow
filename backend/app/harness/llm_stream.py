"""生成侧的流式调用（P7）：真 token 流，而非先算完再切片。

为什么必须改：
    P7 之前 ``websocket.py`` 是「拿到完整回复 → 按 10 字符切片 → sleep(0.02)」，
    那只是把已经算完的结果慢放，用户感知的 TTFT 取决于**整段生成耗时**，
    优化它等于优化一个假指标。真流式要求 LLM ``stream=True``，首个 token
    到达即可下发。

与非流式路径的关系：
    只有在 ``stream_hub`` 里注册过 request_id（即走了 SSE）才启用流式；
    ``/chat`` 与既有测试保持原非流式调用，避免「为了流式把所有路径都改一遍」
    带来的回归面。

TTFT 拆两个数（方案纪律）：
    - ``ttft_status_ms``：第一个状态帧（用户感知「系统在干活」）
    - ``ttft_token_ms``：第一个正文 token（模型能力）
    混成一个数会被追问打穿，所以两个都记。
"""

from __future__ import annotations

import time
from typing import Any

from app.harness.streaming import (
    EVENT_STATUS,
    EVENT_TOKEN,
    StreamHub,
)


async def stream_chat_completion(
    *,
    client: Any,
    hub: StreamHub,
    request_id: str | None,
    status_detail: str = "",
    usage_sink: dict[str, Any] | None = None,
    **create_kwargs: Any,
) -> str:
    """调用 LLM 并逐 token 推事件，返回完整文本。

    未注册 request_id 时退化为普通（非流式）调用，行为与 P7 前完全一致。
    ``usage_sink`` 用于回填 prompt/completion tokens：流式下 usage 只在
    末帧出现，必须从那里取，否则 trace 的 token 数会一直是 0。
    """
    if not hub.is_open(request_id):
        resp = await client.chat.completions.create(**create_kwargs)
        if usage_sink is not None and getattr(resp, "usage", None):
            usage_sink["prompt_tokens"] = resp.usage.prompt_tokens
            usage_sink["completion_tokens"] = resp.usage.completion_tokens
        return resp.choices[0].message.content or ""

    t_start = time.monotonic()
    # 首个状态帧：先让用户看到「开始生成了」，这比等第一个 token 更早
    hub.emit(
        request_id,
        EVENT_STATUS,
        phase="generating",
        detail=status_detail or "正在生成回答",
        ttft_status_ms=0,
    )

    first_token_at: float | None = None
    chunks: list[str] = []

    stream = await client.chat.completions.create(stream=True, **create_kwargs)
    async for event in stream:
        # usage 末帧（DashScope 兼容模式：choices 可能为空但带 usage）
        usage = getattr(event, "usage", None)
        if usage is not None and usage_sink is not None:
            usage_sink["prompt_tokens"] = usage.prompt_tokens
            usage_sink["completion_tokens"] = usage.completion_tokens

        choices = getattr(event, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        piece = getattr(delta, "content", None) if delta is not None else None
        if not piece:
            continue

        if first_token_at is None:
            first_token_at = time.monotonic()
            hub.emit(
                request_id,
                EVENT_STATUS,
                phase="first_token",
                detail="首字已到",
                ttft_token_ms=int((first_token_at - t_start) * 1000),
            )
        chunks.append(piece)
        hub.emit(request_id, EVENT_TOKEN, content=piece)

    return "".join(chunks)
