"""限流（P7）：Redis 令牌桶，按用户维度保护成本与可用性。

保护什么（不是为了防人，是为了防自己被打穿）：
    - 成本：每个请求至少一次 embedding（远端 API，按量计费）+ 一次 LLM 生成；
      被脚本刷 1 万次就是真实账单。
    - 可用性：LLM 并发有限，前排占满后**所有**用户一起排队/超时。
      限流要保住的是正常用户，不是拦住攻击者。

为什么用 Redis 而不是进程内计数：
    uvicorn 多 worker 时进程内计数等于每个 worker 各算一份，实际阈值被放大
    N 倍（N = worker 数）。Redis 是跨 worker 共享的唯一计数源。

为什么按 user_id 而不是租户：
    项目是单人单机、没有多租户载体，写租户级限流属于「无载体设计」——
    面试一问「多租户从哪来」就穿。这里只到 user 粒度。

降级策略：
    Redis 不可用时**放行**并打日志，而不是拒绝。理由：限流是成本/可用性
    保护，不是安全边界；Redis 故障时把服务整体锁死，比暂时不限额更糟。
"""

from __future__ import annotations

import logging
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.config import settings

logger = logging.getLogger(__name__)

_KEY_PREFIX = "ratelimit:"


class TokenBucket:
    """Redis 令牌桶。

    用「时间戳 + 已用令牌」两个值做惰性补充，不需要后台定时器：
    每次请求时按经过时间补桶，容量与速率来自配置。
    """

    def __init__(
        self,
        capacity: int | None = None,
        refill_per_second: float | None = None,
    ) -> None:
        self.capacity = capacity or settings.ratelimit_capacity
        self.rate = refill_per_second or settings.ratelimit_refill_per_second

    @staticmethod
    def _redis():
        try:
            import redis

            client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
            client.ping()
            return client
        except Exception:
            return None

    def check(self, identity: str) -> tuple[bool, float]:
        """返回 (是否放行, 需要等待的秒数)。Redis 不可用时放行。"""
        client = self._redis()
        if client is None:
            logger.warning("限流降级：Redis 不可用，本次放行（%s）", identity)
            return True, 0.0

        key = f"{_KEY_PREFIX}{identity}"
        now = time.time()
        try:
            pipe = client.pipeline()
            pipe.hgetall(key)
            current = pipe.execute()[0] or {}

            tokens = float(current.get("tokens", self.capacity))
            last = float(current.get("ts", now))
            elapsed = max(0.0, now - last)

            # 惰性补充
            tokens = min(self.capacity, tokens + elapsed * self.rate)

            if tokens >= 1.0:
                tokens -= 1.0
                client.hset(key, mapping={"tokens": tokens, "ts": now})
                client.expire(key, 3600)
                return True, 0.0

            need = (1.0 - tokens) / self.rate if self.rate > 0 else 1.0
            client.hset(key, mapping={"tokens": tokens, "ts": now})
            client.expire(key, 3600)
            return False, round(need, 2)
        except Exception as exc:  # Redis 抖动也不阻断主链路
            logger.warning("限流降级：Redis 异常 %s，本次放行", exc)
            return True, 0.0


_bucket: TokenBucket | None = None


def _get_bucket() -> TokenBucket:
    global _bucket
    if _bucket is None:
        _bucket = TokenBucket()
    return _bucket


# 受保护的路径前缀：只对会花钱/会写数据的接口限流，健康检查与静态资源不限
_PROTECTED_PREFIXES = ("/api/v1/chat", "/api/v1/approvals")


def _client_identity(request: Request) -> str:
    """取限流主体：优先 user_id（请求体/头），退化到 IP。"""
    uid = request.headers.get("X-User-Id") or request.query_params.get("user_id")
    if uid:
        return f"user:{uid}"
    # 反代后要用 X-Forwarded-For，否则所有人都算成反代的 IP
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


async def rate_limit_middleware(request: Request, call_next):
    """ASGI 中间件：命中限流返回 429 + Retry-After。"""
    path = request.url.path
    if not any(path.startswith(p) for p in _PROTECTED_PREFIXES):
        return await call_next(request)

    allowed, wait = _get_bucket().check(_client_identity(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={
                "detail": "请求过于频繁，请稍后再试",
                "retry_after": wait,
            },
            headers={"Retry-After": str(max(1, int(wait + 0.999)))},
        )
    return await call_next(request)


def enforce(identity: str) -> None:
    """函数内主动限流（用于 WebSocket 这类不走中间件的入口）。"""
    allowed, wait = _get_bucket().check(identity)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"请求过于频繁，请 {max(1, int(wait + 0.999))} 秒后重试",
        )
