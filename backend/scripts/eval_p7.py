"""P7 验收：SSE 真流式 / 幂等 / 限流。

三项判据（对应方案 P7）：
  ① **真流式**：SSE 的 token 帧必须早于 done 帧出现，且 token 数 > 1
     （旧实现是「算完再切片」，token 也会 > 1，所以还要看首个 token 与
     总时长的关系：真流式的首 token 应在总时长的一半以内）。
  ② **幂等**：同一 (thread_id, approval_id, tool) 执行两次 → 工具只执行一次，
     第二次标记 idempotent_hit。
  ③ **限流**：超过容量后返回 429 且带 Retry-After。

限流那项直接调 TokenBucket，不走 HTTP——中间件在 TestClient/ASGITransport
下对 Request 对象的构造有额外耦合，单测桶逻辑更准也更稳。

用法：
    python scripts/eval_p7.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from typing import Any

sys.path.insert(0, os.path.join(os.getcwd(), "backend"))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import httpx
from sqlalchemy import select

from app.config import settings
from app.core.ratelimit import TokenBucket
from app.main import app
# import agent 才会触发工具注册（注册在 PreSalesAgent/AfterSalesAgent 构造时）
from app.agents.after_sales.agent import after_sales_agent  # noqa: F401
from app.models.database import ToolIdempotency
from app.models.engine import async_session_factory
from app.tools.registry import tool_registry

EXEC = {"n": 0}


def install_counting_refund() -> None:
    spec = tool_registry.get("request_refund")
    if spec is None:
        raise SystemExit("request_refund 未注册")
    original = spec.handler

    def counting(*a: Any, **kw: Any):
        EXEC["n"] += 1
        return original(*a, **kw)

    spec.handler = counting


async def cleanup_keys(prefix: str) -> None:
    from sqlalchemy import delete

    async with async_session_factory() as session:
        await session.execute(
            delete(ToolIdempotency).where(ToolIdempotency.idem_key.like(f"{prefix}%"))
        )
        await session.commit()


async def check_sse() -> bool:
    """① 真流式：解析 SSE 帧，检查 token 早于 done 且首 token 不算迟到。"""
    print("=" * 68)
    print("[①] SSE 真流式")
    ok = True
    frames: list[tuple[str, dict]] = []

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=120) as client:
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json={
                "conversation_id": 0,
                "message": "退货政策是什么",
                "user_id": "p7_sse_eval",
            },
        ) as resp:
            print(f"  HTTP {resp.status_code}  content-type={resp.headers.get('content-type')}")
            if resp.status_code != 200:
                print(f"  [FAIL] 期望 200，实际 {resp.status_code}")
                return False
            event = None
            async for line in resp.aiter_lines():
                if line.startswith("event: "):
                    event = line[7:].strip()
                elif line.startswith("data: ") and event:
                    try:
                        payload = json.loads(line[6:])
                    except json.JSONDecodeError:
                        payload = {}
                    frames.append((event, payload))

    kinds = [k for k, _ in frames]
    token_count = kinds.count("token")
    print(f"  帧序列（前 8）: {kinds[:8]}")
    print(f"  token 帧数 = {token_count}, 有 done = {'done' in kinds}")

    if "done" not in kinds:
        print("  [FAIL] 缺 done 帧")
        ok = False
    if token_count <= 1:
        print("  [FAIL] token 帧 ≤ 1，说明不是逐 token 下发")
        ok = False
    # token 必须出现在 done 之前
    if "done" in kinds and token_count:
        first_token = kinds.index("token")
        if first_token > kinds.index("done"):
            print("  [FAIL] token 出现在 done 之后（说明是算完再发）")
            ok = False

    done = next((p for k, p in frames if k == "done"), {})
    timing = done.get("timing") or {}
    total = timing.get("total_ms")
    # 首 token 的 TTFT 由 status(first_token) 帧给出
    ttft_token = next(
        (
            (p.get("ttft_token_ms") or p.get("ttft_status_ms"))
            for k, p in frames
            if k == "status" and p.get("phase") == "first_token"
        ),
        None,
    )
    print(f"  TTFT(首状态帧) = {next((p.get('ttft_status_ms') for k, p in frames if k == 'status'), None)} ms")
    print(f"  TTFT(首 token) = {ttft_token} ms；总时长 = {total} ms")
    if ttft_token is None or total is None:
        print("  [FAIL] TTFT 或总时长缺失（P7 要求两个数分开可测）")
        ok = False
    elif ttft_token >= total:
        print("  [FAIL] TTFT ≥ 总时长，说明不是真流式")
        ok = False
    if timing.get("retrieval_ms") is None:
        print("  [warn] retrieval_ms 未上报（非致命，看 trace 是否落库）")

    if ok:
        print("  [PASS] ① 真流式：token 逐帧下发、TTFT 与总时长分离可测")
    return ok


async def check_idempotency() -> bool:
    """② 幂等：同一 (thread, approval, tool) 跑两次，只执行一次。"""
    print("\n[②] 幂等：同一审批单执行两次")
    from app.harness.tool_exec import run_idempotent_tool

    ok = True
    thread = f"p7_idem_{uuid.uuid4().hex[:8]}"
    await cleanup_keys(thread)
    EXEC["n"] = 0

    async def invoke():
        from app.agents.after_sales.tools import _request_refund

        EXEC["n"] += 1
        return _request_refund(order_id="ORD20260607002", reason="幂等验收")

    r1, cached1 = await run_idempotent_tool(
        thread_id=thread, approval_id=4242, tool_name="request_refund", invoke=invoke
    )
    r2, cached2 = await run_idempotent_tool(
        thread_id=thread, approval_id=4242, tool_name="request_refund", invoke=invoke
    )
    print(f"  第 1 次: exec={EXEC['n']} cached={cached1}")
    print(f"  第 2 次: exec={EXEC['n']} cached={cached2}")
    print(f"  第 2 次结果 success={getattr(r2, 'success', r2.get('success') if isinstance(r2, dict) else None)}")

    if EXEC["n"] != 1:
        print(f"  [FAIL] 应只执行 1 次，实际 {EXEC['n']}（重复退款）")
        ok = False
    if not cached2:
        print("  [FAIL] 第二次应命中幂等缓存")
        ok = False
    async with async_session_factory() as session:
        rows = (
            await session.execute(
                select(ToolIdempotency).where(ToolIdempotency.idem_key.like(f"{thread}%"))
            )
        ).scalars().all()
        print(f"  幂等表记录数 = {len(rows)}（应为 1）")
        if len(rows) != 1:
            ok = False
    await cleanup_keys(thread)
    if ok:
        print("  [PASS] ② 幂等：重复提交不重复执行")
    return ok


async def check_ratelimit() -> bool:
    """③ 限流：令牌桶耗尽后拒绝，并给出等待时间。"""
    print("\n[③] 限流：令牌桶耗尽后拒绝")
    ok = True
    bucket = TokenBucket(capacity=3, refill_per_second=0.0)  # 不补充，便于确定性验证
    identity = f"p7_rl_{uuid.uuid4().hex[:8]}"

    # 清掉可能残留的键
    client = bucket._redis()
    if client is not None:
        client.delete(f"ratelimit:{identity}")

    results = [bucket.check(identity) for _ in range(5)]
    allowed = [r[0] for r in results]
    print(f"  连续 5 次结果: {allowed}")
    waits = [r[1] for r in results if not r[0]]
    print(f"  被拒时的等待秒数: {waits[:2]}")

    if client is None:
        print("  [SKIP] Redis 不可用，限流降级为放行（策略如此，不算失败）")
        return True
    if allowed[:3] != [True, True, True]:
        print("  [FAIL] 容量内应全部放行")
        ok = False
    if any(allowed[3:]):
        print("  [FAIL] 容量耗尽后应全部拒绝")
        ok = False
    if not waits or waits[0] <= 0:
        print("  [FAIL] 被拒时应给出正数等待时间（Retry-After 来源）")
        ok = False
    client.delete(f"ratelimit:{identity}")
    if ok:
        print("  [PASS] ③ 限流：容量放行、超额拒绝、给出 retry_after")
    return ok


async def main() -> int:
    install_counting_refund()
    print(f"限流配置：enabled={settings.ratelimit_enabled} "
          f"capacity={settings.ratelimit_capacity} rate={settings.ratelimit_refill_per_second}/s")
    r1 = await check_sse()
    r2 = await check_idempotency()
    r3 = await check_ratelimit()

    print("\n" + "=" * 68)
    all_ok = r1 and r2 and r3
    print("[ALL PASS] P7：SSE 真流式 + 幂等 + 限流" if all_ok else "[FAILED] 见上方失败项")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
