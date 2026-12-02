"""Postgres Checkpointer（P6）：LangGraph 状态持久化到 PG（官方 Async 版）。

为什么用 PG 而不是内存/Redis：
- interrupt() 挂起后，图状态要留在所有 worker 共享的存储里。进程内
  MemorySaver 一重启就丢；PostgresSaver 是官方持久化实现，且与本项目
  trace/approvals 同库。
- 杀进程重启后，挂起的审批单能 resume 继续 —— P6 完成判据。

为什么用官方 AsyncPostgresSaver 而不是 PostgresSaver：
- async 图（ainvoke）的 AsyncPregelLoop 走 aget_tuple/aput 等异步方法，
  同步 PostgresSaver 只实现 get_tuple/put，直接调用会抛
  NotImplementedError（基类默认）。
- langgraph.checkpoint.postgres.aio.AsyncPostgresSaver 原生实现 async
  读写，是 async 图的官方正解（不自己造桥接轮子）。

两个坑（本机实测踩过）：
1. psycopg 3 在 Windows 需要 psycopg-binary（纯 python 找不到 libpq）。
2. setup() 建表用 CREATE INDEX CONCURRENTLY，必须在 autocommit 模式。
"""

from __future__ import annotations

import asyncio
import sys

from app.config import settings

_saver = None


def _build_saver():
    """构造 AsyncPostgresSaver 的协程工厂（幂等，模块级缓存）。

    返回一个协程，由调用方 await（ensure_postgres_saver）或 asyncio.run
    （get_postgres_saver）驱动。
    """
    # Windows 上 psycopg async 必须用 SelectorEventLoop。注意：
    # asyncio.set_event_loop_policy() 只在事件循环创建前有效，循环已存在时
    # 设置无效，因此这里不做设置，改为检测并给出明确指引——policy 必须由
    # 进程入口（事件循环创建前，如 main.py / eval 脚本顶部）设置。
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    import psycopg

    url = settings.database_url.replace("+asyncpg", "")

    async def _make():
        if sys.platform == "win32":
            loop = asyncio.get_running_loop()
            if type(loop).__name__ == "ProactorEventLoop":
                raise RuntimeError(
                    "Windows 下 psycopg async 需要 SelectorEventLoop，但当前是 ProactorEventLoop。"
                    "请在进程入口（事件循环创建前）调用："
                    "asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())"
                )
        conn = await psycopg.AsyncConnection.connect(url, connect_timeout=10)
        await conn.set_autocommit(True)  # setup() 里 CREATE INDEX CONCURRENTLY 不能在事务块（async 用 await set_autocommit）
        saver = AsyncPostgresSaver(conn)
        await saver.setup()  # 幂等：已建表则跳过
        return saver

    return _make()


async def ensure_postgres_saver():
    """async 上下文内取全局 AsyncPostgresSaver（懒加载 + 幂等）。

    与 get_postgres_saver() 的区别：本函数在已有事件循环（async agent 的
    run()、eval 脚本的 main()）里安全可用，直接 await 完成连接与建表。
    """
    global _saver
    if _saver is None:
        _saver = await _build_saver()
    return _saver


def get_postgres_saver():
    """同步上下文取全局 AsyncPostgresSaver（懒加载 + 幂等）。

    注意：本函数内部用 asyncio.run()，不能在已运行的事件循环内调用
    （会抛 RuntimeError）。async 场景请用 await ensure_postgres_saver()。
    """
    global _saver
    if _saver is None:
        _saver = asyncio.run(_build_saver())
    return _saver