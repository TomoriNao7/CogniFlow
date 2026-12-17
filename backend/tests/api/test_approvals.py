"""审批 API 契约测试：列表、400/404/409 状态校验、批准/拒绝 resume 与失败回滚。

零外部依赖：替换模块级 ``async_session_factory`` 为替身会话，替换 Agent 的
``resume`` 与实际落库函数，不连 PostgreSQL / LangGraph Checkpointer。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.api.approvals as approvals_api
from tests.api.conftest import FakeResult

BASE = "/api/v1"


def _approval_row(**overrides):
    row = SimpleNamespace(
        id=11,
        conversation_id=3,
        thread_id="3",
        agent_name="after_sales",
        tool_name="refund",
        args_json='{"order_id": "A1"}',
        reason="退款需人工审核",
        status="pending",
        created_at="2026-12-17 10:00:00",
    )
    for k, v in overrides.items():
        setattr(row, k, v)
    return row


@pytest.fixture
def stub_resume(monkeypatch):
    """替换 _agent_by_name，返回记录 resume 参数的列表 + 可指定异常的开关。"""

    calls = []
    holder = {"state": {"final_response": "已为您退款", "handoff": False, "handoff_reason": ""}}

    async def _resume(**kwargs):
        calls.append(kwargs)
        if holder.get("error"):
            raise holder["error"]
        return holder["state"]

    monkeypatch.setattr(
        approvals_api,
        "_agent_by_name",
        lambda _name: SimpleNamespace(resume=_resume),
    )
    return calls, holder


@pytest.fixture(autouse=True)
def stub_reply(monkeypatch):
    async def _noop(_conv_id, _content):
        return None

    monkeypatch.setattr(approvals_api, "_save_reply", _noop)


# ── 列表 ────────────────────────────────────────────────────────────────────

def test_list_approvals_returns_rows(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(rows=[_approval_row()]))
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.get(f"{BASE}/approvals", params={"status": "pending"})
    assert r.status_code == 200
    rows = r.json()["approvals"]
    assert len(rows) == 1
    assert rows[0]["id"] == 11
    assert rows[0]["tool_name"] == "refund"
    assert rows[0]["status"] == "pending"


def test_list_approvals_empty(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(rows=[]))
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.get(f"{BASE}/approvals", params={"status": "all"})
    assert r.status_code == 200
    assert r.json() == {"approvals": []}


# ── 入参 / 状态校验 ─────────────────────────────────────────────────────────

def test_decide_rejects_invalid_decision():
    with pytest.raises(HTTPException) as exc:
        import asyncio

        asyncio.run(approvals_api._decide(1, "maybe"))
    assert exc.value.status_code == 400
    assert "decision" in exc.value.detail


def test_approve_missing_returns_404(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(one=None))
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/999/approve")
    assert r.status_code == 404
    assert "不存在" in r.json()["detail"]


def test_approve_non_pending_returns_409(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(one=_approval_row(status="approved")))
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/approve")
    assert r.status_code == 409
    assert "pending" in r.json()["detail"]


def test_approve_lost_race_returns_409(client_factory, fake_db, monkeypatch):
    """原子 update 命中 0 行（另一个请求已先改掉）→ 409，不重复 resume。"""
    factory, _session = fake_db(
        FakeResult(one=_approval_row()),
        FakeResult(rowcount=0),
    )
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/approve")
    assert r.status_code == 409
    assert "已被处理" in r.json()["detail"]


# ── 批准 / 拒绝 ─────────────────────────────────────────────────────────────

def test_approve_resumes_agent_and_returns_reply(client_factory, fake_db, monkeypatch, stub_resume):
    calls, _holder = stub_resume
    factory, _session = fake_db(
        FakeResult(one=_approval_row()),
        FakeResult(rowcount=1),
    )
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/approve")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["reply"] == "已为您退款"
    assert body["conversation_id"] == 3
    assert body["tool_name"] == "refund"
    assert body["pending_approvals"] == []
    assert calls == [{"thread_id": "3", "approval_id": 11, "approved": True}]


def test_reject_resumes_with_approved_false(client_factory, fake_db, monkeypatch, stub_resume):
    calls, _holder = stub_resume
    factory, _session = fake_db(
        FakeResult(one=_approval_row()),
        FakeResult(rowcount=1),
    )
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/reject")
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"
    assert calls[0]["approved"] is False


def test_approve_returns_remaining_pending_approvals(client_factory, fake_db, monkeypatch, stub_resume):
    """一条工具批有多条高风险调用：resume 后仍挂起时返回下一条审批。"""
    _calls, holder = stub_resume
    holder["state"] = {
        "final_response": "还有一笔待审批",
        "handoff": True,
        "handoff_reason": "pending_approval",
        "__interrupt__": [SimpleNamespace(value={"tool": "refund", "approval_id": 12, "display_name": "退款"})],
    }
    factory, _session = fake_db(
        FakeResult(one=_approval_row()),
        FakeResult(rowcount=1),
    )
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/approve")
    assert r.status_code == 200
    body = r.json()
    assert body["pending_approvals"] == [
        {"tool": "refund", "approval_id": 12, "display_name": "退款"}
    ]
    assert body["handoff"] is True


def test_resume_failure_rolls_back_to_pending(client_factory, fake_db, monkeypatch, stub_resume):
    """resume 抛异常：审批单退回 pending，返回 500，避免悬挂单。"""
    _calls, holder = stub_resume
    holder["error"] = RuntimeError("图恢复失败")
    rollbacks = []

    async def _fake_set_status(approval_id, status):
        rollbacks.append((approval_id, status))

    monkeypatch.setattr(approvals_api, "set_approval_status", _fake_set_status)
    factory, _session = fake_db(
        FakeResult(one=_approval_row()),
        FakeResult(rowcount=1),
    )
    monkeypatch.setattr(approvals_api, "async_session_factory", factory)
    client = client_factory(approvals_api.router)
    r = client.post(f"{BASE}/approvals/11/approve")
    assert r.status_code == 500
    assert "resume" in r.json()["detail"]
    assert rollbacks == [(11, "pending")]


# ── agent 名称映射 ──────────────────────────────────────────────────────────

def test_agent_by_name_maps_three_agents(monkeypatch):
    import app.agents.pre_sales.agent as pre
    import app.agents.during_sales.agent as during
    import app.agents.after_sales.agent as after

    monkeypatch.setattr(pre, "pre_sales_agent", "PRE")
    monkeypatch.setattr(during, "during_sales_agent", "DURING")
    monkeypatch.setattr(after, "after_sales_agent", "AFTER")

    assert approvals_api._agent_by_name("pre_sales") == "PRE"
    assert approvals_api._agent_by_name("during_sales") == "DURING"
    assert approvals_api._agent_by_name("after_sales") == "AFTER"
    assert approvals_api._agent_by_name("unknown") == "AFTER"
