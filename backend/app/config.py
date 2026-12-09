from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# 自动加载 backend/ 目录下的 .env
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_path)
    except ImportError:
        # 未装 python-dotenv，手动解析 .env
        with open(_env_path, encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _key, _val = _line.split("=", 1)
                    os.environ.setdefault(_key.strip(), _val.strip())


@dataclass
class Settings:
    # PostgreSQL
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/cogniflow",
    )

    # Redis
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # 向量存储（pgvector —— 向量存放在 knowledge_chunks.embedding）
    pgvector_collection: str = os.getenv("PGVECTOR_COLLECTION", "knowledge_chunks")

    # Qwen API
    # repr=False 是关键：防止 print(settings) / logger.info(settings) 把密钥打进日志
    qwen_api_key: str = field(
        default_factory=lambda: (
            os.getenv("QWEN_API_KEY", "") or os.getenv("DASHSCOPE_API_KEY", "")
        ),
        repr=False,
    )
    qwen_base_url: str = os.getenv(
        "QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )

    # 模型分配：全部走 .env，换模型不需要改代码
    # QWEN_MODEL 是全局默认模型，三个业务 agent 共用
    llm_model: str = os.getenv("QWEN_MODEL", "qwen-max")
    # 意图分类与对话摘要共用 INTENT_MODEL；不设则复用 QWEN_MODEL
    # 想省钱可单独设 INTENT_MODEL=qwen-turbo（只影响这两处小任务）
    intent_model: str = os.getenv("INTENT_MODEL", "") or llm_model
    pre_sales_model: str = os.getenv("PRE_SALES_MODEL", "") or llm_model
    during_sales_model: str = os.getenv("DURING_SALES_MODEL", "") or llm_model
    after_sales_model: str = os.getenv("AFTER_SALES_MODEL", "") or llm_model
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")

    # 精排模型（须带组织前缀，否则 FlagReranker 无法解析为仓库 ID）
    reranker_model: str = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
    reranker_device: str = os.getenv("RERANKER_DEVICE", "cpu")
    # 精排开关，默认关。83 条全量实测：交叉编码器用 5 条 hit@1 换 4 条
    # allrecall@5，且 CPU 上 24s/query，不适合放进默认链路。
    reranker_enabled: bool = os.getenv("RERANKER_ENABLED", "false").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )

    # Agent 默认值
    max_conversation_turns: int = 10
    summary_trigger_turns: int = 8
    tool_retry_count: int = 3
    tool_timeout_ms: int = 5000
    max_handoff_failures: int = 3

    # 检索默认值
    retrieval_top_k: int = 5

    # ── P5 上下文装配预算 ────────────────────────────────────────
    # 六层上下文装配的最大 token 预算。L1 系统约束（prompt）不可裁，超出
    # 预算抛 BudgetExceeded（说明这份 prompt 太长，不是该裁掉政策边界）；
    # 其余层按「可裁性」在预算内贪心装入。
    context_budget_tokens: int = int(os.getenv("CONTEXT_BUDGET_TOKENS", "6000"))

    # ── P4 证据门控阈值 ──────────────────────────────────────────────
    # 融合分（0.1*BM25 + 0.9*余弦相似度）代表证据强度，三档判定：
    #   top1 ≥ proceed_threshold 且实体覆盖达标 → PROCEED
    #   top1 ≤ refuse_threshold 且实体几乎没对上 → REFUSE
    #   其余 → REWRITE（确定性改写后重检索）
    # 阈值不手工调，由 backend/scripts/eval_gate.py 在「应拒样本 + 有答案
    # 样本」的分数分布上校准。
    gate_enabled: bool = os.getenv("GATE_ENABLED", "true").lower() in (
        "1", "true", "yes", "on"
    )
    gate_proceed_threshold: float = float(os.getenv("GATE_PROCEED_THRESHOLD", "0.60"))
    gate_refuse_threshold: float = float(os.getenv("GATE_REFUSE_THRESHOLD", "0.30"))
    gate_entity_coverage_min: float = float(
        os.getenv("GATE_ENTITY_COVERAGE_MIN", "0.60")
    )

    # 已废弃：similarity_threshold 原先是死参数——只有 admin 接口透传，检索与
    # Agent 链路无人使用。P4 起由 gate_proceed_threshold 取代其语义，保留字段
    # 仅为兼容 admin 接口，不再参与任何判定。
    similarity_threshold: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.75"))

    # ── P8 生成侧出厂质检（Answer Verify）──────────────────────────
    # 生成之后、发用户之前对文本做确定性校验（硬事实出处 / 绝对承诺 /
    # 内部口径 / 无据结论 / 空答）。中文注释里的「出厂」指答案离开 Agent 前。
    # enabled=false 时 verify 节点直接判 OK，用于对照组与排查误拦。
    answer_verify_enabled: bool = os.getenv("ANSWER_VERIFY_ENABLED", "true").lower() in (
        "1", "true", "yes", "on"
    )
    # 最多重写次数：1 表示「REVISE 只救一次」，再不过就 REFUSE 转人工。
    # 不设大值：重写每轮多一次生成成本，且第二次仍不合规说明问题在证据而非措辞。
    answer_verify_max_rewrites: int = int(os.getenv("ANSWER_VERIFY_MAX_REWRITES", "1"))
    # 置信度分三档：≥route 直接路由；≥clarify 反问澄清；<clarify 转人工。
    # 初始值来自「宁可反问也不硬路由」的保守取向，尚未用评估集标定；
    # 标定脚本跑完后回填这里（不在 router.py 里写死，避免两处阈值打架）。
    route_confidence: float = float(os.getenv("ROUTE_CONFIDENCE", "0.80"))
    clarify_confidence: float = float(os.getenv("CLARIFY_CONFIDENCE", "0.55"))

    # ── P7 限流 ──────────────────────────────────────────────────────
    # 令牌桶：容量 = 允许的突发次数，速率 = 每秒补充的令牌。
    # 20 容量 / 0.33 每秒 ≈ 稳定 20 次/分钟，允许短时突发 20 次。
    # 按 user_id 维度限流（不是租户——本项目无多租户载体）。
    ratelimit_enabled: bool = os.getenv("RATELIMIT_ENABLED", "true").lower() in (
        "1", "true", "yes", "on"
    )
    ratelimit_capacity: int = int(os.getenv("RATELIMIT_CAPACITY", "20"))
    ratelimit_refill_per_second: float = float(
        os.getenv("RATELIMIT_REFILL_PER_SECOND", "0.33")
    )

    # ── P7 CORS ──────────────────────────────────────────────────────
    # 允许的来源（逗号分隔）。默认空 = 只允许同源，避免「* + credentials」
    # 这个高危组合；本地联调时把 widget 地址填进 WIDGET_ORIGINS。
    widget_origins: str = os.getenv("WIDGET_ORIGINS", "")

    # 权重互补（和恒为 1）。0.1/0.9 来自 83 条评估集的扫描：0.3 时 hit@1
    # 比 0.1 少命中 6 条，是噪声地板（1 条 ≈ 1.2pt）的 6 倍。
    bm25_weight: float = 0.1
    vector_weight: float = 0.9
    # BM25 分词器：bigram（字符二元组，默认）/ char（单字）/ jieba（词典分词）
    # 单字切分让「电池」和「电饭煲」共享 token，BM25 召回的是「提到这些字的
    # chunk」而非「有答案的 chunk」。83 条实测 Hit@1：char 0.5783 /
    # jieba 0.5663 / bigram 0.6265，故默认 bigram。
    bm25_tokenizer: str = os.getenv("BM25_TOKENIZER", "bigram")

    # 深度思考开关
    # qwen4-max 默认 enable_thinking=true、reasoning_effort=high，
    # 客服场景下会让首字延迟涨到十几秒、token 成本翻几倍，所以默认关掉。
    # 需要更强推理时把 .env 里的 QWEN_ENABLE_THINKING 设为 true。
    enable_thinking: bool = os.getenv("QWEN_ENABLE_THINKING", "false").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )

    def thinking_extra(self, enable: bool | None = None) -> dict[str, bool]:
        """构造深度思考参数。

        DashScope 兼容模式下 enable_thinking 不是 OpenAI 标准字段，
        必须通过 request 的 extra_body 传入，否则会被静默忽略。
        """
        return {"enable_thinking": self.enable_thinking if enable is None else enable}


settings = Settings()
