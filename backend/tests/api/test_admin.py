"""admin 管理端 API 契约测试：看板统计、会话/知识/反馈列表、agent 配置与工具。

零外部依赖：替身会话按 SQL 执行顺序返回预置结果，不连 PostgreSQL。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import app.api.admin as admin_api
from tests.api.conftest import FakeResult

BASE = "/api/v1"


def _conv(**overrides):
    row = SimpleNamespace(
        id=1,
        user_id=10,
        agent_id=1,
        status="active",
        title=None,
        last_message_at=None,
        created_at=None,
    )
    for k, v in overrides.items():
        setattr(row, k, v)
    return row


# ── 看板 ────────────────────────────────────────────────────────────────────

def test_dashboard_stats_structure(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(
        FakeResult(scalar=3),   # total conv
        FakeResult(scalar=1),   # today conv
        FakeResult(scalar=2),   # active
        FakeResult(scalar=1),   # handoff
        FakeResult(scalar=10),  # messages
        FakeResult(scalar=4),   # helpful
        FakeResult(scalar=1),   # unhelpful
        FakeResult(rows=[(1, 3), (2, 1)]),  # agent_distribution .all()
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/dashboard")
    assert r.status_code == 200
    body = r.json()
    assert body["total_conversations"] == 3
    assert body["today_conversations"] == 1
    assert body["active_conversations"] == 2
    assert body["handoff_count"] == 1
    assert body["total_messages"] == 10
    assert body["satisfaction"] == 80.0
    assert body["total_feedback"] == 5
    assert body["agent_distribution"] == [
        {"name": "售前 Agent", "count": 3},
        {"name": "售中 Agent", "count": 1},
    ]


def test_dashboard_no_feedback_satisfaction_is_100(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(
        FakeResult(scalar=0), FakeResult(scalar=0), FakeResult(scalar=0),
        FakeResult(scalar=0), FakeResult(scalar=0), FakeResult(scalar=0),
        FakeResult(scalar=0), FakeResult(rows=[]),
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/dashboard")
    assert r.status_code == 200
    assert r.json()["satisfaction"] == 100.0
    assert r.json()["agent_distribution"] == []


# ── 会话 ────────────────────────────────────────────────────────────────────

def test_conversations_rows_and_title_fallback(client_factory, fake_db, monkeypatch):
    conv = _conv()
    factory, _session = fake_db(
        FakeResult(rows=[conv]),   # 会话查询
        FakeResult(scalar=2),      # 每条会话的消息数
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/conversations", params={"page": 1, "page_size": 20})
    assert r.status_code == 200
    body = r.json()
    assert body["page"] == 1
    assert body["page_size"] == 20
    row = body["rows"][0]
    assert row["id"] == 1
    assert row["agent_name"] == "售前客服"
    assert row["title"] == "会话 #1"
    assert row["message_count"] == 2


def test_conversation_messages(client_factory, fake_db, monkeypatch):
    msg = SimpleNamespace(id=5, role="user", content="你好", created_at=None)
    factory, _session = fake_db(FakeResult(rows=[msg]))
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/conversations/3/messages")
    assert r.status_code == 200
    assert r.json() == {
        "conversation_id": 3,
        "messages": [{"id": 5, "role": "user", "content": "你好", "created_at": None}],
    }


# ── 反馈 ────────────────────────────────────────────────────────────────────

def test_feedback_list_and_stats(client_factory, fake_db, monkeypatch):
    fb = SimpleNamespace(
        id=2, message_id=8, rating="helpful", reason="有用",
        review_status="pending", created_at=None,
    )
    factory, _session = fake_db(
        FakeResult(rows=[fb]),        # list
        FakeResult(scalar=1),         # total
        FakeResult(scalar=1),         # helpful
        FakeResult(scalar=0),         # unhelpful
        FakeResult(scalar=1),         # pending
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    rows = client.get(f"{BASE}/admin/feedback")
    assert rows.status_code == 200
    assert rows.json()["rows"][0]["message_id"] == 8
    stats = client.get(f"{BASE}/admin/feedback/stats")
    assert stats.status_code == 200
    assert stats.json() == {
        "total": 1, "helpful": 1, "unhelpful": 0,
        "satisfaction_rate": 100.0, "pending_review": 1,
    }


# ── 知识库 ──────────────────────────────────────────────────────────────────

def test_knowledge_list_and_stats(client_factory, fake_db, monkeypatch):
    doc = SimpleNamespace(
        id=1, title="FAQ.md", file_type="md", split_method="structure",
        status="done", version=2, created_at=None,
    )
    factory, _session = fake_db(
        FakeResult(rows=[doc]),       # docs
        FakeResult(scalar=4),         # chunk_count
        FakeResult(scalar=9),         # total_retrievals
        FakeResult(scalar=1),         # stats: documents
        FakeResult(scalar=4),         # stats: chunks
        FakeResult(scalar=9),         # stats: retrievals
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/knowledge")
    assert r.status_code == 200
    row = r.json()["rows"][0]
    assert row["title"] == "FAQ.md"
    assert row["chunk_count"] == 4
    assert row["total_retrievals"] == 9
    stats = client.get(f"{BASE}/admin/knowledge/stats")
    assert stats.json() == {"total_documents": 1, "total_chunks": 4, "total_retrievals": 9}


# ── Agent ───────────────────────────────────────────────────────────────────

def test_agents_list_with_params(client_factory, fake_db, monkeypatch):
    agent = SimpleNamespace(
        id=1, name="pre_sales", display_name="售前客服", model="deepseek-chat",
        system_prompt="你是售前客服", status="active",
    )
    params = [SimpleNamespace(param_key="top_k", param_value="5")]
    factory, _session = fake_db(
        FakeResult(rows=[agent]),
        FakeResult(rows=params),
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/agents")
    assert r.status_code == 200
    row = r.json()["agents"][0]
    assert row["name"] == "pre_sales"
    assert row["retrieval_params"] == {"top_k": "5"}


def test_update_agent_not_found_returns_404(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(one=None))
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.put(f"{BASE}/admin/agents/99", json={"model": "x"})
    assert r.status_code == 404


def test_update_agent_applies_fields(client_factory, fake_db, monkeypatch):
    agent = SimpleNamespace(id=1, model="old", system_prompt="old", updated_at=None)
    existing_param = SimpleNamespace(param_key="top_k", param_value="3")
    factory, session = fake_db(
        FakeResult(one=agent),                # 查 agent
        FakeResult(one=existing_param),       # 查 top_k 参数（已存在 → 原地改）
        FakeResult(one=None),                 # 查 bm25_weight（不存在 → 新增）
    )
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.put(f"{BASE}/admin/agents/1", json={
        "model": "deepseek-chat", "system_prompt": "新提示词", "top_k": 8, "bm25_weight": 0.3,
    })
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "agent_id": 1}
    assert agent.model == "deepseek-chat"
    assert agent.system_prompt == "新提示词"
    assert existing_param.param_value == "8"
    added = [o for o in session.added if getattr(o, "param_key", None) == "bm25_weight"]
    assert added and added[0].param_value == "0.3"


# ── 工具 ────────────────────────────────────────────────────────────────────

def test_admin_tools(client_factory, fake_db, monkeypatch):
    tool = SimpleNamespace(
        id=1, name="refund", display_name="退款", description="退款工具",
        http_method="POST", endpoint_url="http://x", version="1", status="active",
        timeout_ms=3000, retry_count=1,
    )
    factory, _session = fake_db(FakeResult(rows=[tool]))
    monkeypatch.setattr(admin_api, "async_session_factory", factory)
    client = client_factory(admin_api.router)
    r = client.get(f"{BASE}/admin/tools")
    assert r.status_code == 200
    row = r.json()["tools"][0]
    assert row["name"] == "refund"
    assert row["timeout_ms"] == 3000


# ── 上传校验 ────────────────────────────────────────────────────────────────

def test_upload_rejects_unsupported_format(client_factory):
    client = client_factory(admin_api.router)
    r = client.post(
        f"{BASE}/admin/knowledge/upload",
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    )
    assert r.status_code == 400
    assert "Unsupported format" in r.json()["detail"]


def test_upload_rejects_empty_filename(client_factory):
    client = client_factory(admin_api.router)
    r = client.post(
        f"{BASE}/admin/knowledge/upload",
        files={"file": ("", b"x", "text/plain")},
    )
    assert r.status_code in (400, 422)
