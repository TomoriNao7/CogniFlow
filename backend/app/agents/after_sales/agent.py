"""售后 Agent：LangGraph 编排 RAG + 工具 + 生成。"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.types import Command

from app.agents.after_sales.prompt import AFTER_SALES_SYSTEM_PROMPT
from app.agents.after_sales.tools import register_after_sales_tools
from app.config import settings
from app.core.memory import memory_store
from app.harness.approval import (
    HIGH_RISK_TOOLS,
    build_reject_result,
    create_approval,
    wait_for_approval,
)
from app.harness.assemble import assemble_context, fallback_tool_context
from app.harness.checkpointer import ensure_postgres_saver
from app.harness.llm_stream import stream_chat_completion
from app.harness.page_context import build_page_context_block
from app.harness.streaming import stream_hub
from app.harness.tool_exec import approval_id_of, run_idempotent_tool
from app.core.resilience import retry_with_backoff, is_retryable, circuit_check
from app.rag.quality_gate import REFUSE, REWRITE, GateDecision, QualityGate
from app.rag.answer_verify import VERIFY_REFUSAL, answer_verifier
from app.rag.reranker import Reranker
from app.rag.retriever import HybridRetriever
from app.tools.registry import tool_registry

_registered = False

# 门控拒答话术：证据不足时的固定回复。
# 为什么写死而不用 LLM 生成：拒答是合规动作，措辞必须稳定可控，不能被模型
# 自由发挥成「大概可以」「建议您试试」这类暗示承诺的说法。
_GATE_REFUSAL = (
    "抱歉，我目前没有查到足够的官方依据来回答这个问题。"
    "为了避免给您错误信息，我先为您转接人工客服核实；"
    "如果您能补充订单号或具体售后单号，我也可以再帮您查一次。"
)


class AgentState(TypedDict):
    conversation_id: int
    user_query: str
    intent: str
    safety_passed: bool
    safety_message: str
    retrieved_docs: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    final_response: str
    handoff: bool
    handoff_reason: str
    trace: dict[str, Any]
    # ── P6 审批 ────────────────────────────────────────────────
    # thread_id：checkpointer 的定位键（= conversation_id），审批单与 resume 都靠它
    thread_id: str
    # agent_name：审批单记录哪个 agent 建的 checkpoint，resume 时据此选图
    agent_name: str
    # pending_approvals：本次工具批里待审批的项 [{approval_id, index, tool, args, display_name}]
    pending_approvals: list[dict[str, Any]]
    # approval_results：approval_id(str) → 是否批准，resume 前后跨节点共享
    approval_results: dict[str, bool]
    # request_id：SSE 流标识（字符串可序列化）；非流式请求为空串。
    # 用外部 stream_hub 注册表按它索引队列，避免把 asyncio.Queue 塞进 state。
    request_id: str
    # ── P8 出厂质检（Answer Verify）───────────────────────────
    # verdict：OK / REVISE / REFUSE；issues 落 trace 便于回放
    verify_verdict: str
    verify_issues: list[dict[str, Any]]
    # hint：REVISE 时给 _generate 的重写约束；非空表示这是第二次生成
    verify_hint: str
    # retried：只重写一次，防死循环
    verify_retried: bool
    # ── 方案甲：客户端页面上下文 ───────────────────────────────
    # 随 ChatRequest.context 传入，作为背景 system 消息注入生成阶段；
    # 不是检索证据，不进入 Answer Verify 的 contexts。
    page_context: dict[str, Any]


class AfterSalesAgent:
    """售后 Agent（LangGraph）。

    流程：retrieve → rerank → decide_tools → call_tools → generate → END
    """

    AGENT_ID = 3

    def __init__(self) -> None:
        global _registered
        if not _registered:
            register_after_sales_tools(agent_id=self.AGENT_ID)
            _registered = True

        self.retriever = HybridRetriever(
            bm25_weight=settings.bm25_weight,
            vector_weight=settings.vector_weight,
            top_k=settings.retrieval_top_k,
        )
        self.reranker = Reranker(model_name=settings.reranker_model)
        # 证据门控：无状态、不调 LLM，实例内部只持有阈值
        self.gate = QualityGate()
        self._llm_client: Any = None
        # 图懒编译：checkpointer（PG）须在 async 上下文构造，故 __init__ 不建图，
        # 首次 run() 时 await 编译（见 _build_graph / run）
        self.graph = None

    @property
    def llm(self) -> Any:
        if self._llm_client is None:
            from openai import AsyncOpenAI

            self._llm_client = AsyncOpenAI(
                api_key=settings.qwen_api_key,
                base_url=settings.qwen_base_url,
            )
        return self._llm_client

    async def _build_graph(self) -> StateGraph:
        workflow = StateGraph(AgentState)

        workflow.add_node("retrieve", self._retrieve)
        workflow.add_node("rerank", self._rerank)
        workflow.add_node("gate", self._gate)
        workflow.add_node("decide_tools", self._decide_tools)
        # 审批两段式：建单（无 interrupt）→ 逐条挂起（只读）→ 执行（永不中断）
        workflow.add_node("prepare_approval", self._prepare_approval)
        workflow.add_node("await_approval", self._await_approval)
        workflow.add_node("call_tools", self._call_tools)
        workflow.add_node("generate", self._generate)
        workflow.add_node("verify", self._verify)

        workflow.set_entry_point("retrieve")
        workflow.add_edge("retrieve", "rerank")
        workflow.add_edge("rerank", "gate")
        # 门控拒答时跳过工具决策，直接进生成节点输出固定拒答话术
        workflow.add_conditional_edges(
            "gate",
            self._should_proceed,
            {"continue": "decide_tools", "refuse": "generate"},
        )
        workflow.add_conditional_edges(
            "decide_tools",
            self._should_call_tools,
            {
                "approval": "prepare_approval",
                "tools": "call_tools",
                "generate": "generate",
            },
        )
        workflow.add_edge("prepare_approval", "await_approval")
        # 逐条处理：还有未决审批就回到 await_approval，全部有结论才执行工具
        workflow.add_conditional_edges(
            "await_approval",
            self._after_await,
            {"wait": "await_approval", "tools": "call_tools"},
        )
        workflow.add_edge("call_tools", "generate")
        # P8 出厂质检：generate → verify；REVISE 回 generate 重写一次
        workflow.add_edge("generate", "verify")
        workflow.add_conditional_edges(
            "verify",
            self._after_verify,
            {"rewrite": "generate", "end": END},
        )

        return workflow.compile(
            checkpointer=await ensure_postgres_saver()  # P6: 状态落 PG，跨进程可恢复（async 上下文构造）
        )

    # ── 节点 ──────────────────────────────────────────────────────────────

    async def _search(self, query: str) -> list[dict[str, Any]]:
        """检索一次，把结果规范成 AgentState 的证据结构。

        抽成独立方法是为了让门控「确定性改写后重检索」复用同一套字段映射，
        避免两处各写一份导致下游读不到 db_chunk_id。
        """
        results = await self.retriever.retrieve(query)
        return [
            {
                "id": r.chunk_id,
                "content": r.content,
                "score": r.score,
                "source": r.source_document,
                "db_chunk_id": r.db_chunk_id,
                "document_id": r.document_id,
            }
            for r in results
        ]

    def _write_retrieval_trace(
        self, state: AgentState, docs: list[dict[str, Any]], query: str, source: str
    ) -> None:
        """把本轮证据写进 trace：检索条数、实际生效的查询、逐块明细。"""
        state["trace"]["retrieval_count"] = len(docs)
        state["trace"]["retrieval_query"] = query
        state["trace"]["retrieval_top_k"] = self.retriever.top_k
        state["trace"]["retrieval_chunks"] = [
            {
                "chunk_id": d["db_chunk_id"],
                "document_id": d["document_id"],
                "score": d["score"],
                "source": source,
                "rank_position": i + 1,
            }
            for i, d in enumerate(docs)
        ]

    async def _retrieve(self, state: AgentState) -> AgentState:
        t0 = time.monotonic()
        try:
            state["retrieved_docs"] = await self._search(state["user_query"])
            self._write_retrieval_trace(
                state, state["retrieved_docs"], state["user_query"], "hybrid"
            )
        except Exception as exc:
            state["retrieved_docs"] = []
            state["trace"]["retrieval_error"] = str(exc)
        state["trace"]["retrieval_ms"] = int((time.monotonic() - t0) * 1000)
        return state

    async def _rerank(self, state: AgentState) -> AgentState:
        t0 = time.monotonic()
        if not state["retrieved_docs"]:
            state["trace"]["rerank_ms"] = 0
            state["trace"]["rerank_mode"] = self.reranker.mode
            return state
        try:
            from app.rag.retriever import RetrievalResult

            raw = [
                RetrievalResult(chunk_id=d["id"], content=d["content"], score=d["score"], source_document=d["source"])
                for d in state["retrieved_docs"]
            ]
            reranked = await self.reranker.rerank(state["user_query"], raw)
            state["trace"]["rerank_mode"] = self.reranker.mode
            # 精排只改顺序与分数，主键字段必须从原结果回填：
            # 重建 RetrievalResult 时没带 db_chunk_id/document_id，直接覆盖会把
            # 这两个字段清零，下游 trace 与门控都会拿不到。
            by_id = {d["id"]: d for d in state["retrieved_docs"]}
            state["retrieved_docs"] = [
                {
                    **by_id.get(r.chunk_id, {}),
                    "id": r.chunk_id,
                    "content": r.content,
                    "score": r.score,
                    "source": r.source_document,
                }
                for r in reranked
            ]
        except Exception as exc:
            state["trace"]["rerank_error"] = str(exc)
        state["trace"]["rerank_ms"] = int((time.monotonic() - t0) * 1000)
        return state

    async def _gate(self, state: AgentState) -> AgentState:
        """证据门控：PROCEED 放行 / REWRITE 确定性改写重检索 / REFUSE 拒答。

        位置选在 rerank 之后、decide_tools 之前：此时既有融合分与证据内容，
        又还没付工具决策与生成的成本，是拦截「证据不足仍强行作答」最划算的点。
        """
        t0 = time.monotonic()
        decision = self.gate.decide(state["user_query"], state["retrieved_docs"])

        # REWRITE：零 LLM 的确定性改写后重检索一次。只重试一次，不做循环，
        # 因为改写只做标点归一与同义词扩展，救不回来的问句多改几次也一样。
        if decision.decision == REWRITE:
            rewritten = self.gate.rewrite(state["user_query"])
            if rewritten and rewritten != state["user_query"]:
                try:
                    docs = await self._search(rewritten)
                    if docs:
                        state["retrieved_docs"] = docs
                        self._write_retrieval_trace(
                            state, docs, rewritten, "hybrid+rewrite"
                        )
                    state["trace"]["gate_rewrite_query"] = rewritten
                    decision = self.gate.decide(rewritten, state["retrieved_docs"])
                except Exception as exc:  # 重检索失败不阻断主链路，按原判定走
                    state["trace"]["gate_rewrite_error"] = str(exc)

        # 改写只能救一次：救不回来就按拒答处理，不带边界证据强行生成
        if decision.decision == REWRITE:
            decision = GateDecision(
                decision=REFUSE,
                reason=f"确定性改写后证据仍不足：{decision.reason}",
                top_score=decision.top_score,
                entity_coverage=decision.entity_coverage,
                entity_hit=decision.entity_hit,
                entity_miss=decision.entity_miss,
            )

        state["trace"]["gate_decision"] = decision.decision
        state["trace"]["gate_reason"] = decision.reason[:250]
        state["trace"]["gate_score"] = round(float(decision.top_score), 3)
        state["trace"]["gate_ms"] = int((time.monotonic() - t0) * 1000)

        if decision.decision == REFUSE:
            state["final_response"] = _GATE_REFUSAL
            state["handoff"] = True
            state["handoff_reason"] = "insufficient_evidence"
        return state

    async def _decide_tools(self, state: AgentState) -> AgentState:
        tools_schema = tool_registry.to_openai_tools(agent_id=self.AGENT_ID)
        if not tools_schema:
            state["tool_calls"] = []
            return state

        knowledge = "\n".join(
            f"[{d['source']}] {d['content']}" for d in state["retrieved_docs"][:3]
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "你是售后客服决策助手。根据用户问题和已有知识库内容，判断是否需要调用工具获取实时数据。\n"
                    "需要实时数据的场景：查询物流信息、查询订单详情、发起退款、查询退款进度。\n"
                    "不需要工具的场景：退换货政策说明、投诉流程咨询（知识库已覆盖）。\n"
                    "如果需要工具，选择最合适的工具并填写参数。如果不需要，返回空数组。"
                ),
            },
            {
                "role": "user",
                "content": f"用户问题：{state['user_query']}\n\n已有知识库内容：\n{knowledge}",
            },
        ]

        t0 = time.monotonic()
        resp = await self.llm.chat.completions.create(
            model=settings.after_sales_model,
            messages=messages,
            tools=tools_schema,
            tool_choice="auto",
            temperature=0.1,
            # 工具决策要快，强制关深度思考
            extra_body=settings.thinking_extra(False),
        )
        state["trace"]["decision_ms"] = int((time.monotonic() - t0) * 1000)

        choice = resp.choices[0]
        state["tool_calls"] = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {}
                state["tool_calls"].append({"name": tc.function.name, "arguments": args})
        return state

    async def _prepare_approval(self, state: AgentState) -> AgentState:
        """为本次工具批里的高风险调用建审批单（不中断）。

        为什么建单放在独立节点：resume 会重跑「含 interrupt 的节点」，若建单与
        interrupt 在同一节点，resume 会重复建单（旧实现即如此，同一 thread 出现
        两张单、第一张永远 pending）。本节点正常返回、状态落 checkpoint，只会
        执行一次。
        """
        pending: list[dict[str, Any]] = []
        for idx, tc in enumerate(state["tool_calls"]):
            if tc["name"] not in HIGH_RISK_TOOLS:
                continue
            spec = tool_registry.get(tc["name"])
            display = spec.definition.display_name if spec else tc["name"]
            thread_id = state.get("thread_id") or str(state["conversation_id"])
            approval_id = await create_approval(
                conversation_id=state["conversation_id"],
                thread_id=thread_id,
                agent_name=state.get("agent_name", "after_sales"),
                tool_name=tc["name"],
                args=tc["arguments"],
                reason="high_risk_requires_approval",
            )
            pending.append(
                {
                    "approval_id": approval_id,
                    "index": idx,
                    "tool": tc["name"],
                    "args": tc["arguments"],
                    "display_name": display,
                }
            )
        state["pending_approvals"] = pending
        state["approval_results"] = {}
        state["trace"]["approvals_created"] = [p["approval_id"] for p in pending]
        return state

    async def _await_approval(self, state: AgentState) -> AgentState:
        """逐条挂起等待审批结论（一次只处理一条）。

        本节点在 resume 时会被重跑，因此只做「读 resume 结果 + 回写 state」，
        没有任何副作用；一次只处理一条，避免同节点多次 interrupt 无法与
        resume 值一一对应。
        """
        results = dict(state.get("approval_results") or {})
        for item in state.get("pending_approvals") or []:
            key = str(item["approval_id"])
            if key in results:
                continue
            approved = await wait_for_approval(item)
            results[key] = approved
            state["approval_results"] = results
            if not approved:
                rejected = state["trace"].setdefault("approval_rejected", [])
                rejected.append(item["tool"])
            return state  # 条件边决定是否继续等下一条
        state["approval_results"] = results
        return state

    async def _call_tools(self, state: AgentState) -> AgentState:
        results: list[dict[str, Any]] = []
        for idx, tc in enumerate(state["tool_calls"]):
            t0 = time.monotonic()
            spec = tool_registry.get(tc["name"])
            if spec is None:
                results.append({"tool": tc["name"], "success": False, "error": "工具未注册"})
                continue

            cb = circuit_check(tc["name"])
            if cb.is_open():
                results.append({"tool": tc["name"], "success": False, "error": "熔断中，请稍后重试"})
                continue

            # ── 高风险工具：只读审批结论，自身不中断（P6） ──────────
            # 本节点若中断，resume 会从头重跑，已批准的工具会被再执行一次
            # （退款=重复退款）。故中断全部前置到 await_approval。
            if tc["name"] in HIGH_RISK_TOOLS and not self._approval_verdict(state, idx):
                results.append(build_reject_result(tc["name"]))
                continue

            try:
                handler = spec.handler
                async def _call():
                    if inspect.iscoroutinefunction(handler):
                        return await handler(**tc["arguments"])
                    else:
                        return await asyncio.to_thread(functools.partial(handler, **tc["arguments"]))

                async def _invoke():
                    return await retry_with_backoff(
                        _call,
                        max_retries=spec.definition.retry_count,
                        base_delay=1.0,
                    )

                # ── 幂等（P7）：高风险工具走「先占位再执行」 ──────────
                # 防三类重复：用户重复点击、retry_with_backoff 重试、
                # SSE 断线重连。非高风险工具不需要（查询天然幂等）。
                cached = False
                if tc["name"] in HIGH_RISK_TOOLS:
                    result, cached = await run_idempotent_tool(
                        thread_id=state.get("thread_id") or str(state["conversation_id"]),
                        approval_id=approval_id_of(state, idx),
                        tool_name=tc["name"],
                        invoke=_invoke,
                    )
                    if cached:
                        state["trace"].setdefault("idempotent_hits", []).append(tc["name"])
                else:
                    result = await _invoke()

                circuit_check(tc["name"]).record_success()
                # 幂等命中时 result 可能是普通 dict（来自缓存 JSON）
                if isinstance(result, dict):
                    results.append({
                        "tool": tc["name"],
                        "success": bool(result.get("success")),
                        "data": result.get("data"),
                        "error": result.get("error"),
                        "idempotent_hit": cached,
                        "duration_ms": int((time.monotonic() - t0) * 1000),
                    })
                else:
                    results.append({
                        "tool": tc["name"],
                        "success": result.success,
                        "data": result.data,
                        "error": result.error,
                        "duration_ms": int((time.monotonic() - t0) * 1000),
                    })
            except Exception as exc:
                circuit_check(tc["name"]).record_failure()
                results.append({"tool": tc["name"], "success": False, "error": str(exc)})
        state["tool_results"] = results
        state["trace"]["tool_call_results"] = results
        return state

    async def _generate(self, state: AgentState) -> AgentState:
        t0 = time.monotonic()

        memory = memory_store.get_or_create(
            state["conversation_id"],
            max_turns=settings.max_conversation_turns,
            summary_trigger=settings.summary_trigger_turns,
        )

        # 门控已判拒答：不调 LLM，直接落固定话术。
        # 两个理由：①拒答是合规动作，措辞不能被模型发挥；②不为「注定要拒」的
        # 问题付生成成本，拒答路径的 generation_ms 恒为 0。
        if state["handoff"] and state["handoff_reason"] == "insufficient_evidence":
            memory.add_turn("user", state["user_query"])
            memory.add_turn("assistant", state["final_response"])
            if hasattr(memory_store, "persist"):
                memory_store.persist(memory)
            state["trace"]["model"] = "gate_refuse"
            state["trace"]["prompt_tokens"] = 0
            state["trace"]["completion_tokens"] = 0
            state["trace"]["generation_ms"] = int((time.monotonic() - t0) * 1000)
            return state

        # ── P5 六层上下文装配（共享装配器，三 agent 同一逻辑） ─────
        system_prompt, ctx_stats = assemble_context(
            system_prompt=AFTER_SALES_SYSTEM_PROMPT,
            memory=memory,
            retrieved_docs=state["retrieved_docs"],
            tool_results=state["tool_results"],
            budget_tokens=settings.context_budget_tokens,
            agent_name="after_sales",
        )
        if ctx_stats["budget_error"]:
            state["trace"]["context_budget_error"] = ctx_stats["budget_error"]
        state["trace"]["context_layers"] = {
            k: {"orig": v["orig"], "kept": v["kept"], "truncated_n": v["truncated_n"]}
            for k, v in ctx_stats.items() if k != "budget_error"
        }

        # P8：重写轮次不再重复记 user 轮次（同一轮问句只入记忆一次）；
        # 质检给出的重写约束作为一条 system 消息追加进本轮上下文。
        if not state.get("verify_hint"):
            memory.add_turn("user", state["user_query"])
            await memory.summarize_async()  # 达到阈值时用 LLM 压缩摘要

        # 会话轮次（L4 逐字层）作为消息，而非塞进 system
        messages = memory.to_messages(system_prompt)
        if state.get("verify_hint"):
            messages.append({"role": "system", "content": state["verify_hint"]})
        # 方案甲：页面上下文只作背景注入，不进检索证据链
        if state.get("page_context"):
            page_block = build_page_context_block(state["page_context"])
            if page_block:
                messages.append({"role": "system", "content": page_block})
        if state["tool_results"] and ctx_stats["budget_error"]:
            # 兜底路径：工具结果以纯文本进 system（旧行为）
            messages.append({"role": "system", "content": fallback_tool_context(state["tool_results"])})

        # P7：走了 SSE（request_id 已注册）就用真 token 流，否则保持原非流式调用。
        # 两条路径的行为返值相同，下游逻辑无需分支。
        usage: dict[str, Any] = {}
        reply = await stream_chat_completion(
            client=self.llm,
            hub=stream_hub,
            request_id=state.get("request_id"),
            status_detail="正在生成售后答复",
            usage_sink=usage,
            model=settings.after_sales_model,
            messages=messages,
            temperature=0.7,
            max_tokens=2048,
            extra_body=settings.thinking_extra(),
        )
        # 回答先不写记忆：等 verify 判定通过（或降级拒答）后再落库，
        # 避免被 REVISE 驳回的版本污染对话历史（见 _verify）。

        # ── 转人工判定 ────────────────────────────────────────────
        if any(kw in state["user_query"] for kw in ["转人工", "人工客服", "找客服", "找人工"]):
            state["handoff"] = True
            state["handoff_reason"] = "user_request"
        elif state["tool_results"] and all(not tr.get("success") for tr in state["tool_results"]):
            state["handoff"] = True
            state["handoff_reason"] = "tool_failure_all"
        elif not state["retrieved_docs"] and not state["tool_results"] and not state["tool_calls"]:
            state["handoff"] = True
            state["handoff_reason"] = "knowledge_gap"

        if hasattr(memory_store, 'persist'):
            memory_store.persist(memory)

        state["final_response"] = reply
        state["trace"]["model"] = settings.after_sales_model
        # 流式下 usage 来自末帧，非流式来自 resp.usage；统一从 usage_sink 取
        state["trace"]["prompt_tokens"] = usage.get("prompt_tokens", 0)
        state["trace"]["completion_tokens"] = usage.get("completion_tokens", 0)
        state["trace"]["generation_ms"] = int((time.monotonic() - t0) * 1000)
        return state

    async def _verify(self, state: AgentState) -> AgentState:
        """P8 出厂质检：回答发用户前做一次确定性校验（R1~R5）。

        为什么放在 generate 之后：gate 只能判「证据够不够」，判不了「话有没有
        说过头」；数字编造、绝对承诺、内部泄露都发生在生成侧。
        重写只做一次：REVISE 时把问题清单塞进 verify_hint，条件边回到 generate；
        再不过就 REFUSE 走固定安全话术并转人工，不做无限循环。
        """
        t0 = time.monotonic()
        # 开关关掉时直接放行：留一条可比对的对照组路径，也便于排查误拦。
        if not settings.answer_verify_enabled:
            state["verify_verdict"] = "OK"
            return state

        # 门控已拒答 / 已被本节点拒答：固定话术无需再验（避免 R4 误判安全话术）
        if state.get("handoff") and state.get("handoff_reason") in (
            "insufficient_evidence",
            "answer_verify_refused",
        ):
            state["verify_verdict"] = "OK"
            return state

        contexts = [d["content"] for d in state["retrieved_docs"]]
        contexts += [json.dumps(tr, ensure_ascii=False) for tr in state["tool_results"]]
        result = answer_verifier.verify(state["final_response"], contexts)

        state["verify_verdict"] = result.verdict
        state["verify_issues"] = [
            {"code": i.code, "message": i.message, "detail": i.detail} for i in result.issues
        ]
        state["trace"]["answer_verify"] = {
            "verdict": result.verdict,
            "codes": result.codes(),
            "issues": state["verify_issues"],
            "retried": bool(state.get("verify_retried")),
            "ms": int((time.monotonic() - t0) * 1000),
        }

        memory = memory_store.get_or_create(
            state["conversation_id"],
            max_turns=settings.max_conversation_turns,
            summary_trigger=settings.summary_trigger_turns,
        )

        if result.verdict == "REFUSE":
            state["final_response"] = VERIFY_REFUSAL
            state["handoff"] = True
            state["handoff_reason"] = "answer_verify_refused"
            memory.add_turn("assistant", state["final_response"])
            if hasattr(memory_store, "persist"):
                memory_store.persist(memory)
            return state

        if (
            result.verdict == "REVISE"
            and settings.answer_verify_max_rewrites > 0
            and not state.get("verify_retried")
        ):
            # 只重写一次：置标记，条件边走回 generate
            state["verify_retried"] = True
            state["verify_hint"] = answer_verifier.build_rewrite_hint(result)
            return state

        # OK；或重写后仍 REVISE → 降级为转人工，不再继续生成
        if result.verdict == "REVISE":
            state["final_response"] = VERIFY_REFUSAL
            state["handoff"] = True
            state["handoff_reason"] = "answer_verify_refused"
            # 清空约束：否则 _after_verify 仍认为可以重写 → 死循环
            state["verify_hint"] = ""
            # 对外记最终处置 REFUSE；原始 REVISE 单独留档，统计与排查互不干扰
            state["verify_verdict"] = "REFUSE"
            state["trace"].setdefault("answer_verify", {})["downgraded_from"] = "REVISE"
        memory.add_turn("assistant", state["final_response"])
        if hasattr(memory_store, "persist"):
            memory_store.persist(memory)
        return state

    def _after_verify(self, state: AgentState) -> str:
        """verify 之后的分流：还有重写机会就回 generate，否则结束。"""
        if state.get("verify_verdict") == "REVISE" and state.get("verify_hint"):
            return "rewrite"
        return "end"

    # ── 条件边 ────────────────────────────────────────────────────

    def _should_proceed(self, state: AgentState) -> str:
        """门控拒答就跳去生成节点输出固定话术，否则继续工具决策。"""
        return "refuse" if state["handoff"] else "continue"

    def _should_call_tools(self, state: AgentState) -> str:
        """工具决策后的分流：有高风险调用先建审批单，否则原路走。"""
        if not state["tool_calls"]:
            return "generate"
        if any(tc["name"] in HIGH_RISK_TOOLS for tc in state["tool_calls"]):
            return "approval"
        return "tools"

    def _after_await(self, state: AgentState) -> str:
        """await_approval 之后：还有未决审批就继续等，否则去执行工具。"""
        results = state.get("approval_results") or {}
        for item in state.get("pending_approvals") or []:
            if str(item["approval_id"]) not in results:
                return "wait"
        return "tools"

    def _approval_verdict(self, state: AgentState, index: int) -> bool:
        """按工具调用下标查审批结论；无审批单视为未批准（宁可拒绝执行）。"""
        results = state.get("approval_results") or {}
        for item in state.get("pending_approvals") or []:
            if item.get("index") == index:
                return bool(results.get(str(item["approval_id"]), False))
        return False

    # ── 对外 API ──────────────────────────────────────────────────────────

    async def run(
        self,
        conversation_id: int,
        user_query: str,
        thread_id: str | None = None,
        request_id: str | None = None,
        page_context: dict[str, Any] | None = None,
    ) -> AgentState:
        """执行一次 agent 流程。

        ``request_id``（P7）：SSE 流标识。非空且已在 stream_hub 注册时，
        ``_generate`` 走真 token 流并把事件推给端点；为空则保持非流式。
        """
        tid = thread_id or str(conversation_id)
        initial: AgentState = {
            "conversation_id": conversation_id,
            "user_query": user_query,
            "intent": "after_sales",
            "safety_passed": True,
            "safety_message": "",
            "retrieved_docs": [],
            "tool_calls": [],
            "tool_results": [],
            "final_response": "",
            "handoff": False,
            "handoff_reason": "",
            "trace": {},
            "thread_id": tid,
            "agent_name": "after_sales",
            "pending_approvals": [],
            "approval_results": {},
            "request_id": request_id or "",
            "verify_verdict": "",
            "verify_issues": [],
            "verify_hint": "",
            "verify_retried": False,
            "page_context": dict(page_context or {}),
        }
        config = {"configurable": {"thread_id": tid}}
        # 图懒编译：checkpointer（PG）只能在 async 上下文构造，首次 run 时编译
        if self.graph is None:
            self.graph = await self._build_graph()
        return await self.graph.ainvoke(initial, config=config)

    async def resume(self, thread_id: str, approval_id: int, approved: bool) -> dict[str, Any]:
        """审批后驱动挂起的图继续执行（P6 跨进程 resume 的入口）。

        必须用与原 run 相同的 thread_id，LangGraph 才能从 PG checkpoint 里
        找到挂起现场；resume 值由 await_approval 节点的 interrupt() 接收。
        """
        if self.graph is None:
            self.graph = await self._build_graph()
        return await self.graph.ainvoke(
            Command(resume={"approved": approved, "approval_id": approval_id}),
            config={"configurable": {"thread_id": thread_id}},
        )


# 单例
after_sales_agent = AfterSalesAgent()
