# CogniFlow —— Agentic RAG 电商客服 Agent Harness

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2%2B-1C3C3C)](https://github.com/langchain-ai/langgraph)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

面向售前 / 售中 / 售后全链路的客服 Agent 工程化项目：**混合检索 RAG + 证据门控 + 生成后质检 + 四层记忆 + LangGraph 编排 + 人工审批 + 真流式 SSE**，并配有一套可量化的评测与 CI 门禁，以及运营后台与演示商城客户端。

## 架构总览

```
用户消息
  → 脱敏 → 内容安全 → 意图分类（clarify / handoff / agent）
  → 路由到三 Agent 之一（pre_sales / during_sales / after_sales）
  → LangGraph 图：
      retrieve  混合检索（pgvector 余弦 0.9 + BM25 0.1 加权融合）
      → rerank  可选精排（默认关闭，分数模式兜底）
      → gate    证据质量门控（continue / refuse）
      → decide_tools →（需审批）prepare_approval → await_approval → call_tools
      → generate  六层上下文装配 + 四层记忆 + 流式生成
      → verify  生成后确定性质检（OK / REVISE 重写一次 / REFUSE 兜底话术）
  → SSE 事件流（status / token / citation / needs_approval / handoff / done / error）
  → 消息与 trace 落 PostgreSQL（异步 Checkpointer 支持中断恢复）
```


## 核心特性

### 检索与证据
- **混合检索**：pgvector 余弦相似度（权重 0.9）+ BM25（权重 0.1，bigram 分词）加权融合，`weighted:0.1` 为基线策略
- **多格式知识库**：Markdown / FAQ / PDF / Word / Excel / 纯文本，结构化切分并携带文档标题与章节锚点
- **证据门控（Quality Gate）**：生成前判断检索证据是否足以作答，不足则拒答并给出替代路径，避免无依据承诺
- **可选精排**：Cross Encoder 精排默认关闭（`RERANKER_ENABLED=false`），不可用时退化为分数模式

### 生成与质检
- **三 Agent 路由**：LLM 意图分类 + 关键词降级；售前（商品 / 优惠 / 会员）、售中（支付 / 地址 / 发票）、售后（物流 / 退款 / 投诉）
- **Function Calling**：13 个工具（12 个业务工具 + 联网搜索），覆盖商品、库存、订单、物流、退款、会员、优惠券、发票、改地址、支付状态等
- **Answer Verify（生成后质检）**：确定性规则三态 `OK / REVISE / REFUSE`
  - R1 硬事实必须有出处（金额、时效、容量、型号、条款号、日期等）
  - R2 绝对承诺必须有条件词（结构化表格行放宽，散文句不放宽）
  - R3 内部口径泄露 → 直接 REFUSE
  - R4 无证据结论 → REVISE；R5 空答 → REFUSE
  - 最多重写 1 次（`ANSWER_VERIFY_MAX_REWRITES=1`），重写仍不过则降级为固定拒答话术并转人工
  - `extra_checks` 挂点预留给语义级 judge（当前未接入，见评测小节）
- **页面上下文**：`POST /chat` 与 `POST /chat/stream` 可在请求体 `context` 中携带页面信息（`page`、`product_id`、`order_id`、`member_level`、`cart_count` 等），服务端做白名单过滤与长度截断后作为背景 system 消息注入，不写入用户会话记忆

### 编排与工程化
- **六层上下文装配**：L1 系统约束（不可裁）/ L2 用户画像 / L3 事实卡（keep_if_hit）/ L4 摘要与近轮对话 / L5 检索证据（by_value）/ L6 工具结果，总预算 6000 tokens，超预算有降级路径
- **四层记忆**：M1 摘要 / M2 用户画像 / M3 fact_card / M4 notes，Redis 持久化（24h TTL），Redis 不可用时退化为进程内存储
- **工具容错**：指数退避重试 + 熔断器，区分网络错误与业务错误
- **人工审批（HITL）**：高风险工具（改地址、退款等）走 interrupt 挂起 → 审批中心通过/驳回 → 恢复执行；审批恢复后在新的线程上继续对话
- **幂等**：审批动作按 `approval_id` 落 `tool_idempotency` 表，防止重复点击 / 重试 / SSE 重连导致重复退款
- **限流**：基于 Redis 的令牌桶按 user_id 维度限流（默认容量 20，可关闭），Redis 不可用时放行并打日志
- **真流式 SSE**：`POST /api/v1/chat/stream`，帧格式 `id: / event: / data:`，token 帧载荷为 `{"content": ...}`，每 15s 心跳
- **Postgres Checkpointer**：LangGraph 状态异步持久化，支持多轮对话与审批中断恢复

### 前端
- **pnpm monorepo**：`frontend/shared`（设计系统 + 组件 + API 客户端 + 会话 store）、`frontend/admin`（运营后台）、`frontend/client`（演示商城客户端）
- **shared**：UI 组件、framer-motion 动效组件、按 `sessionKey` 分桶的会话 store、按真实 SSE 协议重写的 API 客户端
- **admin**：登录 + 总览、会话列表（内嵌客服测试）、审批中心、Trace 回放、知识库、评测看板、配置七个页面
- **client**：占位商城（首页 / 商品详情 / 购物车 / 订单 / 客服中心），各页内嵌 `ChatPanel` 并携带页面上下文，全局悬浮 `ChatWidget`；商城数据为前端 mock，预设问题和数据访问均预留替换接口

## 技术栈

| 层面 | 选型 |
|------|------|
| 后端框架 | Python 3.11+ / FastAPI / LangGraph |
| LLM | Qwen（DashScope 兼容接口，意图模型与三 Agent 模型可分别配置） |
| Embedding | text-embedding-v3（1024 维） |
| 向量存储 | PostgreSQL + pgvector |
| 关键词检索 | BM25Okapi（bigram 分词，内存 + pickle 持久化） |
| 重排序 | Cross Encoder（bge-reranker-v2-m3，可选，默认关闭） |
| 状态持久化 | PostgreSQL + langgraph-checkpoint-postgres |
| 记忆 / 缓存 / 限流 | Redis（不可用时内存降级） |
| 数据库 | PostgreSQL + SQLAlchemy 2.0 async（asyncpg） |
| 前端 | React 18 + TypeScript + Vite + Tailwind CSS + zustand + framer-motion |
| 部署 | Docker Compose（pg / redis / api 三服务） |

## 快速开始

### 方式一：Docker Compose

```bash
# 1. 配置 API Key
cp backend/.env.example backend/.env   # 填入 QWEN_API_KEY 等

# 2. 启动 pg / redis / api（首次会自动建表）
docker compose up -d --build

# 3. 注入知识库（容器内执行）
docker compose exec api python scripts/ingest.py --rebuild

# 4. 验证
curl http://localhost:8000/health
```

### 方式二：本地开发

```bash
# 1. 环境准备：Python 3.11+、Node 18+、pnpm、PostgreSQL(pgvector)、Redis

# 2. 后端依赖与配置
cp backend/.env.example backend/.env     # 填入 QWEN_API_KEY
cd backend && pip install -r requirements.txt

# 3. 注入知识库（切分 → 向量化 → pgvector + BM25）
python scripts/ingest.py --rebuild

# 4. 启动后端
uvicorn app.main:app --reload --port 8000

# 5. 启动前端（另开终端）
cd frontend && pnpm install
pnpm dev:admin     # http://localhost:5174
pnpm dev:client    # http://localhost:5175
```

### 接口速查

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 健康检查（数据库 / BM25 / 向量 / 门控配置） |
| POST | `/api/v1/chat` | 非流式对话（`conversation_id` 必填，首次可传 0） |
| POST | `/api/v1/chat/stream` | SSE 流式对话 |
| POST | `/api/v1/feedback` | 反馈（`message_id` + `helpful` / `not_helpful`） |
| GET | `/api/v1/tools` | 工具列表 |
| GET | `/api/v1/approvals?status=pending` | 待审批列表 |
| POST | `/api/v1/approvals/{id}/approve` | 审批通过并恢复执行 |
| POST | `/api/v1/approvals/{id}/reject` | 审批驳回 |
| GET | `/api/v1/trace/{trace_id}` | Trace 回放（检索分块、重排、门控、生成、工具） |
| GET | `/api/v1/admin/*` | 后台 API（总览 / 会话 / 反馈 / 知识库 / Agent / 工具） |

## 评测与门禁

评测集位于 `backend/eval/`：

| 文件 | 条数 | 用途 |
|------|------|------|
| `queries.jsonl` | 83 | 检索评测（跨实体规则 / 政策条款 / 售后流程 / 单品属性 / 促销与券） |
| `queries_no_answer.jsonl` | 10 | 拒答与澄清评测 |
| `queries_multiturn.jsonl` | 36（10 组） | 多轮检索与原句改写评测 |
| `queries_generation.jsonl` | 50 | 生成侧评测（5 桶各 8 + 拒答 / 澄清 10） |
| `baselines.json` | — | 冻结基线，CI 门禁据此判定回归 |

已冻结基线（`backend/eval/baselines.json`，2026-12-09）：

| 指标 | 基线 |
|------|------|
| 检索 Hit@1（weighted:0.1） | 0.7952 |
| 检索 Hit@5 | 0.9639 |
| 检索 MRR@10 | 0.8708 |
| 检索 nDCG@5 | 0.8596 |
| 生成 M1 硬事实无出处率（代理指标） | 0.0 |
| 生成 M2 误承诺拦截率 / 漏检率 | 1.0 / 0.0 |
| 生成 M3 越权泄露率（硬约束） | 0.0 |
| 生成 M4 拒答正确率 / 应答误拒率 | 1.0 / 0.0732 |
| 生成 M5 引用锚点命中率 | 0.9756 |
| 生成耗时 p50 | 6725 ms（上限 9000） |
| 稳定性（3 轮 × 10 样本）漂移 | 0 |

复现命令：

```bash
cd backend
export PYTHONPATH=$PWD

# 规则单测：Answer Verify 正负例
python scripts/eval_answer_verify.py

# 检索评测（JSON 输出）
python scripts/eval_retrieval.py --strategy weighted:0.1 --json

# 生成评测（3 轮 + 稳定性子集）
python scripts/eval_generation.py --runs 3 --stability 10

# CI 门禁（规则单测 + 生成基线与基线对比，可选重跑检索）
python scripts/gate_ci.py [--with-retrieval]
```

门禁判定：规则单测必须全部通过；生成指标相对基线容差 ±0.05 不得劣化，M3 越权泄露零容忍；`--with-retrieval` 时检索 Hit@1 不得低于基线 −0.02。任一失败退出码非 0。

> 边界：M1 是「硬事实无出处率」代理指标，不能等同于语义忠实度；语义级异族 judge 当前为待办，未纳入门禁，`AnswerVerifier.extra_checks` 已预留挂点。

## 项目结构

```
CogniFlow/
├── backend/
│   ├── app/
│   │   ├── agents/              # 三 Agent（pre_sales / during_sales / after_sales）+ router.py 意图路由
│   │   ├── api/                 # chat.py / sse.py / approvals.py / trace.py / admin.py / websocket.py
│   │   ├── core/                # memory.py 四层记忆 / security.py 安全与脱敏 / resilience.py 重试熔断 / idempotency.py / ratelimit.py
│   │   ├── harness/             # context.py + assemble.py 六层上下文 / approval.py / checkpointer.py / streaming.py / llm_stream.py / page_context.py / tool_exec.py
│   │   ├── rag/                 # splitter / embedder / vector_store(pgvector) / bm25_store / retriever / reranker / quality_gate / answer_verify / ingestion
│   │   ├── tools/               # registry.py + web_search.py + 13 个业务工具
│   │   ├── models/              # database.py（ORM）+ engine.py
│   │   └── config.py            # 环境变量配置
│   ├── scripts/                 # ingest.py + 评测 / 门禁 / 校验脚本
│   ├── eval/                    # 评测集与 baselines.json
│   ├── data/                    # 知识库文档（pre_sales 9 / during_sales 3 / after_sales 7）
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── shared/                  # @cogniflow/shared 设计系统 + 组件 + API 客户端 + 会话 store
│   ├── admin/                   # 运营控制台（Vite 5174）
│   └── client/                  # 演示商城客户端（Vite 5175）
├── prototype/                   # 静态设计原型（user-widget / admin-console）
├── docker-compose.yml
├── schema.sql
└── README.md
```

## 配置项（backend/.env 常用）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `QWEN_API_KEY` | — | 必填，DashScope API Key |
| `QWEN_MODEL` | `qwen-max` | 默认生成模型 |
| `INTENT_MODEL` / `PRE_SALES_MODEL` / `DURING_SALES_MODEL` / `AFTER_SALES_MODEL` | — | 分环节模型覆盖 |
| `EMBEDDING_MODEL` | `text-embedding-v3` | 1024 维向量 |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/cogniflow` | 数据库连接 |
| `REDIS_URL` | `redis://localhost:6379/0` | 记忆 / 限流缓存 |
| `BM25_TOKENIZER` | `bigram` | BM25 分词方式（bigram / char / jieba） |
| `GATE_ENABLED` / `GATE_PROCEED_THRESHOLD` / `GATE_REFUSE_THRESHOLD` | `true` / `0.60` / `0.30` | 证据门控 |
| `ANSWER_VERIFY_ENABLED` / `ANSWER_VERIFY_MAX_REWRITES` | `true` / `1` | 生成后质检与重写次数 |
| `RERANKER_ENABLED` | `false` | 是否启用 Cross Encoder 精排 |
| `CONTEXT_BUDGET_TOKENS` | `6000` | 上下文装配预算 |
| `RATELIMIT_ENABLED` / `RATELIMIT_CAPACITY` | `true` / `20` | 令牌桶限流 |

## License

本项目基于 [MIT License](./LICENSE) 开源。