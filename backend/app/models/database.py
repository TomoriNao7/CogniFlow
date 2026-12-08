"""CogniFlow ORM 模型，对应 schema.sql 的 MVP 核心表。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from pgvector.sqlalchemy import Vector


class Base(DeclarativeBase):
    pass


def utcnow_naive() -> datetime:
    """当前 UTC 时间，不带时区。

    库里所有时间列都是 timestamp without time zone，直接写 tz-aware 的
    datetime 会让 asyncpg 抛 DataError（can't subtract offset-naive and
    offset-aware datetimes），并把整个落库事务打回去。统一在入口去掉时区。
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ── 模型注册表 ────────────────────────────────────────────────────────────

class ModelRegistry(Base):
    __tablename__ = "model_registry"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(128))
    endpoint_url: Mapped[str] = mapped_column(String(512), nullable=False)
    api_key_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    context_window: Mapped[Optional[int]] = mapped_column(Integer)
    max_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    pricing_tier: Mapped[Optional[str]] = mapped_column(String(16))
    cost_per_1k_input: Mapped[Optional[float]] = mapped_column(Numeric(10, 6))
    cost_per_1k_output: Mapped[Optional[float]] = mapped_column(Numeric(10, 6))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ── 内容安全 ────────────────────────────────────────────────────────────

class ContentSafetyRule(Base):
    __tablename__ = "content_safety_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    last_hit_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ── 管理员 ──────────────────────────────────────────────────────────────────────

class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="operator")
    status: Mapped[str] = mapped_column(String(16), default="active")
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ── Agent ─────────────────────────────────────────────────────────────────────

class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(128))
    model: Mapped[str] = mapped_column(String(32), nullable=False)
    system_prompt: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    retrieval_params: Mapped[list[AgentRetrievalParam]] = relationship(
        back_populates="agent", lazy="selectin"
    )


class AgentRetrievalParam(Base):
    __tablename__ = "agent_retrieval_params"
    __table_args__ = (UniqueConstraint("agent_id", "param_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"), nullable=False)
    param_key: Mapped[str] = mapped_column(String(64), nullable=False)
    param_value: Mapped[str] = mapped_column(String(128), nullable=False)

    agent: Mapped[Agent] = relationship(back_populates="retrieval_params")


# ── 意图定义 ────────────────────────────────────────────────────────

class IntentDefinition(Base):
    __tablename__ = "intent_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    intent_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(128))
    target_agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    example_utterances: Mapped[Optional[str]] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    target_agent: Mapped[Agent] = relationship(lazy="selectin")


class SlotDefinition(Base):
    __tablename__ = "slot_definitions"
    __table_args__ = (UniqueConstraint("intent_name", "slot_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    intent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    slot_name: Mapped[str] = mapped_column(String(64), nullable=False)
    slot_type: Mapped[str] = mapped_column(String(32), nullable=False)
    question_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    validation_rule: Mapped[Optional[str]] = mapped_column(String(256))
    is_required: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── 工具 ──────────────────────────────────────────────────────────────────────

class Tool(Base):
    __tablename__ = "tools"
    __table_args__ = (UniqueConstraint("name", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(128))
    description: Mapped[Optional[str]] = mapped_column(Text)
    endpoint_url: Mapped[str] = mapped_column(String(512), nullable=False)
    http_method: Mapped[str] = mapped_column(String(8), default="POST")
    timeout_ms: Mapped[int] = mapped_column(Integer, default=5000)
    retry_count: Mapped[int] = mapped_column(Integer, default=2)
    auth_type: Mapped[str] = mapped_column(String(32), default="none")
    auth_credential_ref: Mapped[Optional[str]] = mapped_column(String(128))
    version: Mapped[str] = mapped_column(String(16), default="1.0")
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    parameters: Mapped[list[ToolParameter]] = relationship(
        back_populates="tool", lazy="selectin"
    )


class ToolParameter(Base):
    __tablename__ = "tool_parameters"

    id: Mapped[int] = mapped_column(primary_key=True)
    tool_id: Mapped[int] = mapped_column(ForeignKey("tools.id"), nullable=False)
    param_name: Mapped[str] = mapped_column(String(64), nullable=False)
    param_type: Mapped[str] = mapped_column(String(32), nullable=False)
    param_desc: Mapped[Optional[str]] = mapped_column(String(256))
    is_required: Mapped[bool] = mapped_column(Boolean, default=False)
    default_value: Mapped[Optional[str]] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    tool: Mapped[Tool] = relationship(back_populates="parameters")


class AgentTool(Base):
    __tablename__ = "agent_tools"
    __table_args__ = (UniqueConstraint("agent_id", "tool_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"), nullable=False)
    tool_id: Mapped[int] = mapped_column(ForeignKey("tools.id"), nullable=False)
    tool_version: Mapped[Optional[str]] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── 用户 ──────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    nickname: Mapped[Optional[str]] = mapped_column(String(128))
    phone: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class UserAttribute(Base):
    __tablename__ = "user_attributes"
    __table_args__ = (UniqueConstraint("user_id", "attr_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    attr_key: Mapped[str] = mapped_column(String(64), nullable=False)
    attr_value: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class UserTag(Base):
    __tablename__ = "user_tags"
    __table_args__ = (UniqueConstraint("user_id", "tag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    tag: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── 会话与消息 ───────────────────────────────────────────────────

class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    agent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("agents.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    title: Mapped[Optional[str]] = mapped_column(String(256))
    source: Mapped[str] = mapped_column(String(32), default="widget")
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", lazy="selectin"
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(8), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    trace: Mapped[Optional[MessageTrace]] = relationship(back_populates="message", uselist=False)


class MessageTrace(Base):
    __tablename__ = "message_traces"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), unique=True, nullable=False)
    intent_agent: Mapped[Optional[str]] = mapped_column(String(64))
    intent_confidence: Mapped[Optional[float]] = mapped_column(Numeric(4, 3))
    intent_duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    retrieval_query: Mapped[Optional[str]] = mapped_column(Text)
    retrieval_recalled_count: Mapped[Optional[int]] = mapped_column(Integer)
    retrieval_top_k: Mapped[Optional[int]] = mapped_column(Integer)
    retrieval_duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    rerank_model: Mapped[Optional[str]] = mapped_column(String(64))
    rerank_mode: Mapped[Optional[str]] = mapped_column(String(16))
    rerank_duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    # P4 证据门控：本次回答的证据判定结果与依据，供 /trace 回放与误拒率复盘
    gate_decision: Mapped[Optional[str]] = mapped_column(String(16))
    gate_reason: Mapped[Optional[str]] = mapped_column(String(256))
    gate_score: Mapped[Optional[float]] = mapped_column(Numeric(4, 3))
    generation_model: Mapped[Optional[str]] = mapped_column(String(32))
    generation_prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    generation_completion_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    generation_ttft_ms: Mapped[Optional[int]] = mapped_column(Integer)
    generation_duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    message: Mapped[Message] = relationship(back_populates="trace")


class TraceFunctionCall(Base):
    __tablename__ = "trace_function_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    trace_id: Mapped[int] = mapped_column(ForeignKey("message_traces.id"), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_version: Mapped[Optional[str]] = mapped_column(String(16))
    parameters: Mapped[Optional[str]] = mapped_column(Text)
    is_success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    result_summary: Mapped[Optional[str]] = mapped_column(Text)
    attempt_index: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TraceRetrievalChunk(Base):
    """每次 trace 的检索命中明细，记录命中了哪个 chunk、排第几、来自哪路检索。

    与 schema.sql 的 trace_retrieval_chunks 对齐，额外加 `source` 列，
    用于区分命中的 chunk 由哪路检索贡献（bm25 / vector / hybrid / rerank）。
    """

    __tablename__ = "trace_retrieval_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    trace_id: Mapped[int] = mapped_column(ForeignKey("message_traces.id"), nullable=False)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id"), nullable=False)
    chunk_id: Mapped[int] = mapped_column(ForeignKey("knowledge_chunks.id"), nullable=False)
    score: Mapped[float] = mapped_column(Numeric(6, 4), nullable=False)
    rank_position: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="hybrid")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── 反馈 ───────────────────────────────────────────────────────────────────

class Feedback(Base):
    __tablename__ = "feedbacks"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), nullable=False)
    rating: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    reviewed_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("admin_users.id"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ── 知识库 ─────────────────────────────────────────────────────────────

class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)
    split_method: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[Optional[str]] = mapped_column(String(512))
    original_filename: Mapped[Optional[str]] = mapped_column(String(256))
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer)  # schema 中为 BIGINT
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admin_users.id"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_document: Mapped[Optional[str]] = mapped_column(String(256))
    embedding: Mapped[Optional[list[float]]] = mapped_column(Vector(1024))
    retrieval_count: Mapped[int] = mapped_column(Integer, default=0)
    last_retrieved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChunkMetadata(Base):
    __tablename__ = "chunk_metadata"
    __table_args__ = (UniqueConstraint("chunk_id", "meta_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[int] = mapped_column(ForeignKey("knowledge_chunks.id"), nullable=False)
    meta_key: Mapped[str] = mapped_column(String(64), nullable=False)
    meta_value: Mapped[Optional[str]] = mapped_column(String(512))


class ChunkTag(Base):
    __tablename__ = "chunk_tags"
    __table_args__ = (UniqueConstraint("chunk_id", "tag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[int] = mapped_column(ForeignKey("knowledge_chunks.id"), nullable=False)
    tag: Mapped[str] = mapped_column(String(128), nullable=False)


# ── 转人工 ────────────────────────────────────────────────────────────────────

class HumanHandoff(Base):
    __tablename__ = "human_handoffs"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    intent_agent: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    claimed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admin_users.id"), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class HandoffSlot(Base):
    __tablename__ = "handoff_slots"
    __table_args__ = (UniqueConstraint("handoff_id", "slot_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    handoff_id: Mapped[int] = mapped_column(ForeignKey("human_handoffs.id"), nullable=False)
    slot_name: Mapped[str] = mapped_column(String(64), nullable=False)
    slot_value: Mapped[Optional[str]] = mapped_column(String(256))


class HandoffAgentAttempt(Base):
    __tablename__ = "handoff_agent_attempts"
    __table_args__ = (UniqueConstraint("handoff_id", "attempt_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    handoff_id: Mapped[int] = mapped_column(ForeignKey("human_handoffs.id"), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_index: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[str] = mapped_column(String(128), nullable=False)
    error_detail: Mapped[Optional[str]] = mapped_column(Text)


# ── 高风险工具审批（P6） ─────────────────────────────────────────────────

class Approval(Base):
    """高风险工具执行前的审批单（interrupt() 挂起 → 人工 approve/reject）。

    与 HumanHandoff 的区别：转人工是「整单交给人工处理」；本表是「单个
    高风险工具（退款/改址/承诺赔付）执行前授权一次」，批准后 resume 继续
    执行该工具，其余流程仍由 Agent 走。
    """

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 会话可能还没落库（首轮请求先跑图后落库），故允许为空：
    # 定位挂起图只依赖 thread_id，conversation_id 仅用于后台展示与回溯。
    conversation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("conversations.id"), nullable=True
    )
    # LangGraph 的 thread_id（= conversation_id），resume 时定位到挂起的图
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 哪个 agent 建的 checkpoint：resume 必须用同一张图（三 agent 图结构不同），
    # 只靠 thread_id 无法反推，故在审批单上显式记录。
    agent_name: Mapped[str] = mapped_column(
        String(32), nullable=False, default="after_sales"
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    args_json: Mapped[str] = mapped_column(Text, nullable=False)      # 工具参数（JSON 字符串）
    reason: Mapped[Optional[str]] = mapped_column(String(256))         # 为什么需要审批
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/approved/rejected
    decided_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admin_users.id"), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── 高风险工具幂等（P7） ─────────────────────────────────────────────────

class ToolIdempotency(Base):
    """高风险工具的执行去重表：一张审批单只允许执行一次。

    为什么要落库而不是只放 Redis：幂等是**资金安全**约束（重复退款 = 真金
    白银），必须持久且可审计。Redis 挂掉不应该让系统变成「可以重复退款」。
    ``idem_key`` 建唯一索引，并发下靠 It 兜住：先插入者执行，后插入者
    直接读结果。
    """

    __tablename__ = "tool_idempotency"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 幂等键：{thread_id}:{approval_id}:{tool_name}，唯一约束在此列
    idem_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    # 工具返回值的 JSON 快照（pending 占位 / 最终结果）
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
