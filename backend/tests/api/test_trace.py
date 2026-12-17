"""trace 回放 API 契约测试：404、完整字段、chunk 明细与工具调用。

零外部依赖：替身会话按 SQL 调用顺序返回预置结果，不连 PostgreSQL。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import app.api.trace as trace_api
from tests.api.conftest import FakeResult

BASE = "/api/v1"


def _trace_row(**overrides):
    row = SimpleNamespace(
        id=7,
        message_id=42,
        intent_agent="pre_sales",
        intent_confidence=0.92,
        retrieval_query="iPhone 15 Pro 价格",
        retrieval_recalled_count=20,
        retrieval_top_k=5,
        retrieval_duration_ms=45,
        rerank_model="bge-reranker",
        rerank_mode="cross_encoder",
        rerank_duration_ms=18,
        gate_decision="proceed",
        gate_reason="score_above_threshold",
        gate_score=0.81,
        generation_model="deepseek-chat",
        generation_prompt_tokens=1200,
        generation_completion_tokens=180,
        generation_duration_ms=1500,
    )
    for k, v in overrides.items():
        setattr(row, k, v)
    return row


def test_trace_not_found_returns_404(client_factory, fake_db, monkeypatch):
    factory, _session = fake_db(FakeResult(one=None))
    monkeypatch.setattr(trace_api, "async_session_factory", factory)
    client = client_factory(trace_api.router)
    r = client.get(f"{BASE}/trace/999")
    assert r.status_code == 404
    assert "not found" in r.json()["detail"]


def test_trace_returns_full_snapshot(client_factory, fake_db, monkeypatch):
    chunk_rc = SimpleNamespace(chunk_id=101, document_id=5, source="hybrid", score=0.9, rank_position=1)
    kc = SimpleNamespace(content="iPhone 15 Pro 售价 7999 元", source_document="faq.md", document_id=5)
    doc = SimpleNamespace(title="商品价格 FAQ")
    tool = SimpleNamespace(tool_name="refund", is_success=True, result_summary="已退款", duration_ms=230)

    factory, _session = fake_db(
        FakeResult(one=_trace_row()),          # MessageTrace
        FakeResult(one=SimpleNamespace(content="iPhone 15 Pro 多少钱")),  # Message
        FakeResult(rows=[chunk_rc]),           # TraceRetrievalChunk 列表（scalars().all()）
        FakeResult(one=kc),                    # KnowledgeChunk
        FakeResult(one=doc),                   # KnowledgeDocument
        FakeResult(rows=[tool]),               # TraceFunctionCall 列表
    )
    monkeypatch.setattr(trace_api, "async_session_factory", factory)
    client = client_factory(trace_api.router)
    r = client.get(f"{BASE}/trace/7")
    assert r.status_code == 200
    body = r.json()
    assert body["trace_id"] == 7
    assert body["message_id"] == 42
    assert body["message_content"] == "iPhone 15 Pro 多少钱"
    assert body["intent_agent"] == "pre_sales"
    assert body["intent_confidence"] == 0.92
    assert body["gate_decision"] == "proceed"
    assert body["gate_score"] == 0.81
    assert body["generation_model"] == "deepseek-chat"
    assert body["retrieval_chunks"] == [{
        "chunk_id": 101,
        "document_id": 5,
        "source": "hybrid",
        "score": 0.9,
        "rank_position": 1,
        "content": "iPhone 15 Pro 售价 7999 元",
        "source_document": "faq.md",
        "document_title": "商品价格 FAQ",
    }]
    assert body["tool_calls"] == [{
        "tool_name": "refund",
        "is_success": True,
        "result_summary": "已退款",
        "duration_ms": 230,
    }]


def test_trace_missing_message_and_chunk_still_returns(client_factory, fake_db, monkeypatch):
    """消息或 chunk 对应的知识被删掉：轨迹仍可回放，null 字段不炸。"""
    chunk_rc = SimpleNamespace(chunk_id=101, document_id=5, source="vector", score=0.5, rank_position=1)
    factory, _session = fake_db(
        FakeResult(one=_trace_row(gate_score=None)),
        FakeResult(one=None),             # Message 已删
        FakeResult(rows=[chunk_rc]),
        FakeResult(one=None),             # KnowledgeChunk 已删
        FakeResult(rows=[]),              # tool_calls 空
    )
    monkeypatch.setattr(trace_api, "async_session_factory", factory)
    client = client_factory(trace_api.router)
    r = client.get(f"{BASE}/trace/7")
    assert r.status_code == 200
    body = r.json()
    assert body["message_content"] is None
    assert body["gate_score"] is None
    assert body["retrieval_chunks"][0]["content"] is None
    assert body["retrieval_chunks"][0]["document_title"] is None
