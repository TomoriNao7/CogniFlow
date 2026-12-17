"""API 契约测试公共夹具：隔离 FastAPI 应用 + 最小异步会话替身。

为什么不用 `app.main.app`：
    - `TestClient(app)` 进入 `with` 时会执行 lifespan（连 PG、加载 BM25、预热精排）；
    - 全局 app 在导入时按 settings 决定是否挂 Redis 限流中间件。
    契约测试只关心路由、校验与响应结构，所以自建裸 FastAPI 实例，只 include 被测 router。

为什么用替身会话：
    - 各 API 模块是 `from app.models.engine import async_session_factory` 直接 import 的，
      不是 `Depends(get_session)`，测试里 monkeypatch 模块属性即可替换；
    - 替身会话按调用顺序返回预置结果，覆盖各查询的分支，不碰真实 PostgreSQL。
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeResult:
    """最小 SQLAlchemy Result 替身：支持 scalar_one_or_none / scalars().all() / scalar() / rowcount。"""

    def __init__(self, *, one=None, rows=None, rowcount: int = 0, scalar=None):
        self._one = one
        self._rows = rows if rows is not None else []
        self.rowcount = rowcount
        self._scalar = scalar

    def scalar_one_or_none(self):
        return self._one

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class FakeSession:
    """最小异步会话替身：`execute` 按调用顺序消费预置结果。"""

    def __init__(self, results):
        self._results = list(results)
        self.added: list = []
        self._pending: list = []
        self.commits = 0
        # refresh 时给未赋 id 的模型对象补一个自增主键，
        # 让 _save_conversation / _save_message 能拿到真实返回 id。
        self._next_id = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt):
        if not self._results:
            raise AssertionError("FakeSession 没有更多预置结果，请检查 SQL 调用顺序")
        return self._results.pop(0)

    def add(self, obj):
        self.added.append(obj)
        self._pending.append(obj)

    def _assign_id(self, obj):
        """给未赋主键的模型对象补一个自增 id（模拟数据库自增列）。"""
        if getattr(obj, "id", None) is None:
            self._next_id += 1
            obj.id = self._next_id

    async def commit(self):
        self.commits += 1
        for obj in self._pending:
            self._assign_id(obj)
        self._pending.clear()

    async def flush(self):
        for obj in self._pending:
            self._assign_id(obj)

    async def refresh(self, obj):
        self._assign_id(obj)

    def close(self):
        pass


@pytest.fixture
def client_factory():
    """按 router 构造隔离的 TestClient（不跑 lifespan、不挂限流中间件）。"""

    def _make(router):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        return TestClient(app)

    return _make


@pytest.fixture
def fake_db():
    """返回 `_make(*results)`：绑定预置结果表的 async_session_factory 替身与会话实例。"""

    def _make(*results):
        session = FakeSession(results)

        def _factory():
            return session

        return _factory, session

    return _make
