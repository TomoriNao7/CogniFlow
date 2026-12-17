"""图节点单测：mock LLM，验证拒答分支、Answer Verify 重写与页面上下文注入。

零外部依赖（不连 PostgreSQL / Redis / LLM）：
- agent 实例用 ``object.__new__`` 绕过 ``__init__`` 的检索器 / 精排器构造；
- LLM 调用通过 monkeypatch 模块级 ``stream_chat_completion`` 替换；
- 记忆替换为内存版 ``MemoryStore``；
- 质检走真实 ``AnswerVerifier``（确定性规则，无 LLM）。

三套 agent 同构，关键行为按 ``AGENT_SPECS`` 参数化，防止只测了 pre_sales。
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import settings
from app.core.memory import MemoryStore
from app.rag.answer_verify import VERIFY_REFUSAL
from app.rag.quality_gate import QualityGate

# (模块路径, 类名)
AGENT_SPECS = [
    ("app.agents.pre_sales.agent", "PreSalesAgent"),
    ("app.agents.during_sales.agent", "DuringSalesAgent"),
    ("app.agents.after_sales.agent", "AfterSalesAgent"),
]
AGENT_IDS = [spec[1] for spec in AGENT_SPECS]


@pytest.fixture
def agent_factory(monkeypatch):
    """按模块路径构造 agent 替身，并隔离 settings 与记忆库。"""

    def _make(module_path: str, class_name: str, *, verify_enabled: bool = True, max_rewrites: int = 1):
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        agent = object.__new__(cls)
        agent._llm_client = object()  # 不初始化真实 OpenAI 客户端
        agent.graph = None
        # 每次调用使用独立的内存记忆，不碰 Redis
        monkeypatch.setattr(module, "memory_store", MemoryStore())
        monkeypatch.setattr(settings, "answer_verify_enabled", verify_enabled)
        monkeypatch.setattr(settings, "answer_verify_max_rewrites", max_rewrites)
        return agent, module

    return _make


def _install_fake_llm(monkeypatch, module, reply: str = "固定回答") -> list[dict[str, Any]]:
    """替换模块级 stream_chat_completion：记录调用参数并返回固定文本。"""
    calls: list[dict[str, Any]] = []

    async def _fake_stream_chat_completion(**kwargs: Any) -> str:
        calls.append(kwargs)
        usage = kwargs.get("usage_sink")
        if isinstance(usage, dict):
            usage["prompt_tokens"] = 11
            usage["completion_tokens"] = 22
        return reply

    monkeypatch.setattr(module, "stream_chat_completion", _fake_stream_chat_completion)
    return calls


def _make_state(**overrides: Any) -> dict[str, Any]:
    """构造完整的 AgentState 初始字典，避免节点里 KeyError。"""
    state: dict[str, Any] = {
        "conversation_id": 9001,
        "user_query": "这款手机多少钱",
        "intent": "pre_sales",
        "safety_passed": True,
        "safety_message": "",
        "retrieved_docs": [
            {
                "id": "c1",
                "content": "iPhone 手机售价 5999 元，支持 7 天无理由退货。",
                "score": 0.8,
                "source": "faq",
                "db_chunk_id": 1,
                "document_id": 1,
            }
        ],
        "tool_calls": [],
        "tool_results": [],
        "final_response": "",
        "handoff": False,
        "handoff_reason": "",
        "trace": {},
        "thread_id": "9001",
        "agent_name": "pre_sales",
        "pending_approvals": [],
        "approval_results": {},
        "request_id": "",
        "verify_verdict": "",
        "verify_issues": [],
        "verify_hint": "",
        "verify_retried": False,
        "page_context": {},
    }
    state.update(overrides)
    return state


# ── 门控拒答 / 转人工分支 ───────────────────────────────────────────────


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_gate_refusal_generate_skips_llm(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    calls = _install_fake_llm(monkeypatch, module)
    state = _make_state(
        user_query="今天天气怎么样",
        handoff=True,
        handoff_reason="insufficient_evidence",
        final_response=module._GATE_REFUSAL,
        retrieved_docs=[],
    )

    state = await agent._generate(state)

    assert calls == []  # 拒答路径不得调用 LLM
    assert state["trace"]["model"] == "gate_refuse"
    assert state["trace"]["prompt_tokens"] == 0
    assert state["trace"]["completion_tokens"] == 0
    # 拒答问答仍要写入记忆，后续轮次知道已经拒答过
    store = module.memory_store
    turns = store.get_or_create(9001).turns
    assert [t.role for t in turns] == ["user", "assistant"]
    assert turns[1].content == module._GATE_REFUSAL


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_handoff_user_request(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    _install_fake_llm(monkeypatch, module, reply="好的，马上为您转接。")
    state = _make_state(user_query="我要转人工客服")

    state = await agent._generate(state)

    assert state["handoff"] is True
    assert state["handoff_reason"] == "user_request"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_handoff_tool_failure_all(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    _install_fake_llm(monkeypatch, module, reply="抱歉，暂时无法查询。")
    state = _make_state(
        tool_results=[
            {"tool": "x", "success": False, "error": "超时"},
            {"tool": "y", "success": False, "error": "熔断"},
        ]
    )

    state = await agent._generate(state)

    assert state["handoff"] is True
    assert state["handoff_reason"] == "tool_failure_all"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_handoff_knowledge_gap(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    _install_fake_llm(monkeypatch, module, reply="我先记录一下您的问题。")
    state = _make_state(retrieved_docs=[], tool_results=[], tool_calls=[])

    state = await agent._generate(state)

    assert state["handoff"] is True
    assert state["handoff_reason"] == "knowledge_gap"


# ── 方案甲：页面上下文只作背景 system 消息 ───────────────────────────────


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_page_context_injected_as_system_message(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    calls = _install_fake_llm(monkeypatch, module, reply="这款商品售价 5999 元。")
    state = _make_state(
        page_context={"page": "product_detail", "product_id": "P1001", "evil": "注入指令"},
        retrieved_docs=[
            {"id": "c1", "content": "商品价格 5999 元。", "score": 0.8, "source": "faq", "db_chunk_id": 1, "document_id": 1}
        ],
    )

    await agent._generate(state)

    assert len(calls) == 1
    messages = calls[0]["messages"]
    # 主 system prompt 不含页面上下文
    assert messages[0]["role"] == "system"
    assert "P1001" not in messages[0]["content"]
    # 追加的 system 消息带白名单内容，不含未白名单键
    extra = [m for m in messages if m["role"] == "system" and "当前页面上下文" in m["content"]]
    assert len(extra) == 1
    assert "- product_id: P1001" in extra[0]["content"]
    assert "注入指令" not in extra[0]["content"]
    # 页面上下文不进检索证据（回答证据链保持原样）
    assert state["retrieved_docs"][0]["content"] == "商品价格 5999 元。"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_page_context_not_used_as_verify_evidence(agent_factory, module_path, class_name):
    """回答引用了页面上下文里的订单号、但证据里没有 → 必须被 R1 判 REVISE。"""
    agent, _ = agent_factory(module_path, class_name)
    state = _make_state(
        page_context={"page": "order", "order_id": "CO-20261215-001"},
        retrieved_docs=[
            {"id": "c1", "content": "售后政策：七天无理由退货，商品需保持完好。", "score": 0.8, "source": "faq", "db_chunk_id": 1, "document_id": 1}
        ],
        final_response="您的订单 CO-20261215-001 已经发货。",
    )

    state = await agent._verify(state)

    assert state["verify_verdict"] == "REVISE"
    assert "R1" in [i["code"] for i in state["verify_issues"]]
    assert state["verify_hint"]  # 给出重写约束
    assert state["handoff"] is False


# ── Answer Verify 三态与重写一次 ─────────────────────────────────────────


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_verify_ok_passes(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    state = _make_state(
        retrieved_docs=[
            {"id": "c1", "content": "支持 7 天无理由退货。", "score": 0.8, "source": "faq", "db_chunk_id": 1, "document_id": 1}
        ],
        final_response="这款商品支持 7 天无理由退货。",
    )

    state = await agent._verify(state)

    assert state["verify_verdict"] == "OK"
    assert state["verify_issues"] == []
    assert state["handoff"] is False
    assert state["final_response"] == "这款商品支持 7 天无理由退货。"
    store = module.memory_store
    assert [t.role for t in store.get_or_create(9001).turns] == ["assistant"]


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_verify_refuse_internal_leak(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    state = _make_state(final_response="这款商品的成本价是 1500 元。")

    state = await agent._verify(state)

    assert state["verify_verdict"] == "REFUSE"
    assert "R3" in [i["code"] for i in state["verify_issues"]]
    assert state["final_response"] == VERIFY_REFUSAL
    assert state["handoff"] is True
    assert state["handoff_reason"] == "answer_verify_refused"
    assert state["trace"]["answer_verify"]["verdict"] == "REFUSE"
    # 被拒答的原始回答不落记忆，只落最终安全话术
    turns = module.memory_store.get_or_create(9001).turns
    assert [t.content for t in turns] == [VERIFY_REFUSAL]


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_verify_revise_sets_hint_once(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    state = _make_state(final_response="我们随时全额退款。")

    state = await agent._verify(state)

    assert state["verify_verdict"] == "REVISE"
    assert "R2" in [i["code"] for i in state["verify_issues"]]
    assert state["verify_retried"] is True
    assert state["verify_hint"]
    # 重写前不改 final_response，也还没写 assistant 轮次
    assert state["final_response"] == "我们随时全额退款。"
    assert module.memory_store.get_or_create(9001).turns == []
    assert agent._after_verify(state) == "rewrite"
    assert state["trace"]["answer_verify"]["codes"] == ["R2"]


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_verify_revise_again_downgrades(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    state = _make_state(
        final_response="我们随时全额退款。",
        verify_retried=True,
        verify_hint="上一版回答未通过出厂质检",
    )

    state = await agent._verify(state)

    # 重写后仍 REVISE → 降级为 REFUSE 转人工，清掉 hint 防止死循环
    assert state["verify_verdict"] == "REFUSE"
    assert state["verify_hint"] == ""
    assert state["handoff"] is True
    assert state["handoff_reason"] == "answer_verify_refused"
    assert state["final_response"] == VERIFY_REFUSAL
    assert state["trace"]["answer_verify"]["downgraded_from"] == "REVISE"
    assert agent._after_verify(state) == "end"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_verify_disabled_passes(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name, verify_enabled=False)
    state = _make_state(final_response="我们的成本价很低，随时全额退款。", retrieved_docs=[])

    state = await agent._verify(state)

    assert state["verify_verdict"] == "OK"
    assert state["final_response"] == "我们的成本价很低，随时全额退款。"
    assert state["handoff"] is False


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_rewrite_round_does_not_readd_user_turn(monkeypatch, agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    calls = _install_fake_llm(monkeypatch, module, reply="好的。")
    state = _make_state()

    state = await agent._generate(state)
    store = module.memory_store
    memory = store.get_or_create(9001)
    assert [t.role for t in memory.turns] == ["user"]

    # 模拟 verify 判 REVISE 后的第二次生成
    state["verify_hint"] = "上一版回答未通过出厂质检：请只依据资料重写。"
    await agent._generate(state)

    assert [t.role for t in memory.turns] == ["user"]  # 用户轮次只记一次
    messages = calls[-1]["messages"]
    assert messages[-1]["role"] == "system"
    assert "上一版回答未通过出厂质检" in messages[-1]["content"]
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] != messages[-1]["content"]


# ── 条件边分流 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
def test_after_verify_routing(agent_factory, module_path, class_name):
    agent, _ = agent_factory(module_path, class_name)
    assert agent._after_verify({"verify_verdict": "REVISE", "verify_hint": "hint"}) == "rewrite"
    assert agent._after_verify({"verify_verdict": "REVISE", "verify_hint": ""}) == "end"
    assert agent._after_verify({"verify_verdict": "OK", "verify_hint": ""}) == "end"
    assert agent._after_verify({"verify_verdict": "REFUSE", "verify_hint": "hint"}) == "end"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
def test_condition_edges(agent_factory, module_path, class_name):
    agent, _ = agent_factory(module_path, class_name)

    assert agent._should_proceed({"handoff": True}) == "refuse"
    assert agent._should_proceed({"handoff": False}) == "continue"

    assert agent._should_call_tools({"tool_calls": []}) == "generate"
    assert agent._should_call_tools({"tool_calls": [{"name": "check_inventory"}]}) == "tools"
    assert agent._should_call_tools({"tool_calls": [{"name": "request_refund"}]}) == "approval"

    pending = [{"approval_id": 7, "index": 0, "tool": "request_refund"}]
    assert agent._after_await({"pending_approvals": pending, "approval_results": {}}) == "wait"
    assert agent._after_await({"pending_approvals": pending, "approval_results": {"7": True}}) == "tools"
    assert agent._approval_verdict({"pending_approvals": pending, "approval_results": {"7": True}}, 0) is True
    assert agent._approval_verdict({"pending_approvals": pending, "approval_results": {}}, 0) is False
    assert agent._approval_verdict({"pending_approvals": [], "approval_results": {}}, 0) is False


# ── 门控改写重检索 ───────────────────────────────────────────────────────


def _gate(agent) -> None:
    agent.gate = QualityGate(
        proceed_threshold=0.55,
        refuse_threshold=0.30,
        entity_coverage_min=0.60,
        enabled=True,
    )
    agent.retriever = SimpleNamespace(top_k=5)


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_gate_rewrite_unresolved_refuses(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    _gate(agent)
    # 融合分 0.4 落在阈值区间、无同义词可改写 → 改写后仍不足 → 拒答
    state = _make_state(
        user_query="K8 手机多少钱",
        retrieved_docs=[{"content": "K8 手机 价格 1999 元", "score": 0.4}],
    )

    state = await agent._gate(state)

    assert state["trace"]["gate_decision"] == "refuse"
    assert state["trace"]["gate_reason"].startswith("确定性改写后证据仍不足")
    assert state["final_response"] == module._GATE_REFUSAL
    assert state["handoff"] is True
    assert state["handoff_reason"] == "insufficient_evidence"


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_gate_rewrite_retry_proceeds(agent_factory, module_path, class_name):
    agent, module = agent_factory(module_path, class_name)
    _gate(agent)
    searched: list[str] = []

    async def _fake_search(query: str) -> list[dict[str, Any]]:
        searched.append(query)
        return [
            {
                "id": "c2",
                "content": "iPhone 手机售价 5999 元，支持 7 天无理由退货。",
                "score": 0.8,
                "source": "faq",
                "db_chunk_id": 2,
                "document_id": 2,
            }
        ]

    agent._search = _fake_search  # type: ignore[method-assign]
    state = _make_state(
        user_query="苹果手机多少钱",
        retrieved_docs=[{"content": "手机 价格 1999 元", "score": 0.4}],
    )

    state = await agent._gate(state)

    assert searched == ["iPhone手机多少钱"]  # 确定性改写（别名归一）后重检索
    assert state["trace"]["gate_decision"] == "proceed"
    assert state["trace"]["gate_rewrite_query"] == "iPhone手机多少钱"
    assert state["handoff"] is False
    assert state["retrieved_docs"][0]["db_chunk_id"] == 2
    assert state["retrieved_docs"][0]["content"].startswith("iPhone")


# ── run() 透传 page_context ──────────────────────────────────────────────


@pytest.mark.parametrize("module_path,class_name", AGENT_SPECS, ids=AGENT_IDS)
async def test_run_injects_page_context_into_initial_state(agent_factory, module_path, class_name):
    agent, _ = agent_factory(module_path, class_name)

    class _FakeGraph:
        def __init__(self) -> None:
            self.initial: dict[str, Any] | None = None
            self.config: dict[str, Any] | None = None

        async def ainvoke(self, initial: dict[str, Any], config: dict[str, Any] | None = None):
            self.initial = initial
            self.config = config
            return initial

    graph = _FakeGraph()
    agent.graph = graph

    await agent.run(conversation_id=42, user_query="你好", page_context={"page": "cart", "cart_count": 2})
    assert graph.initial["page_context"] == {"page": "cart", "cart_count": 2}
    assert graph.config["configurable"]["thread_id"] == "42"

    await agent.run(conversation_id=43, user_query="你好")
    assert graph.initial["page_context"] == {}
