/* ============================================================================
   后端 API 类型定义
   与 backend/app/api/* 及 schemas 对齐，前后端共享，避免字段漂移。
   注意：所有接口都直接返回 JSON 本体，没有 {code, data} 外层包装。
   ========================================================================== */

/** 对话角色 */
export type ChatRole = 'user' | 'assistant';

/** 会话上下文（方案甲：随 ChatRequest 传入，作为背景 system 消息注入） */
export interface ChatContext {
  /** 业务页面来源：product_detail / order_detail / cart / member / global 等 */
  page?: string;
  /** 商品 ID */
  product_id?: string | number;
  /** 商品名称 */
  product_name?: string;
  /** 订单号 */
  order_id?: string | number;
  /** 会员等级 */
  member_level?: string;
  /** 购物车件数 */
  cart_count?: number;
  /** 页面搜索词 */
  query?: string;
  /** 任意扩展标量；后端只取白名单键，嵌套结构会被忽略 */
  [key: string]: string | number | undefined;
}

/** 流式/非流式对话请求（与 backend/app/schemas/chat.py ChatRequest 对齐） */
export interface ChatRequest {
  /** 会话 ID；新会话传 0，由后端新建并返回真实 id */
  conversation_id: number;
  /** 用户标识 */
  user_id?: string;
  /** 用户消息 */
  message: string;
  /** 方案甲：客户端页面上下文 */
  context?: ChatContext;
}

/** 非流式对话响应 */
export interface ChatResponse {
  conversation_id: number;
  message_id?: number | null;
  reply: string;
  intent: string;
  handoff: boolean;
  handoff_reason: string;
  trace?: Record<string, unknown> | null;
}

/** 对话反馈请求（rating 取值 helpful / not_helpful） */
export interface FeedbackRequest {
  message_id: number;
  rating: 'helpful' | 'not_helpful';
  reason?: string;
}

/** SSE 事件负载基类 */
export interface SseEventBase {
  seq?: number;
  event: string;
}

/** 状态帧：首个帧带 intent/agent/decision，后续为 detail 文案 */
export interface SseStatusData {
  phase?: string;
  intent?: string;
  agent?: string;
  confidence?: number;
  decision?: string;
  detail?: string;
  ttft_status_ms?: number;
  ttft_token_ms?: number;
}

export interface SseTokenData {
  content: string;
}

export interface SseCitationData {
  chunk_id?: number;
  score?: number;
  rank?: number;
}

export interface SseNeedsApprovalData {
  approval_id?: number;
  tool?: string;
  message?: string;
}

export interface SseHandoffData {
  reason?: string;
  message?: string;
}

export interface SseDoneData {
  reply: string;
  conversation_id?: number;
  handoff?: boolean;
  handoff_reason?: string;
  decision?: string;
  gate?: { decision?: string; score?: number };
  timing?: {
    total_ms?: number;
    generation_ms?: number;
    retrieval_ms?: number;
    gate_ms?: number;
  };
  tokens?: { prompt?: number; completion?: number };
}

export interface SseErrorData {
  code?: string;
  message?: string;
}

/** 审批任务（与 backend/app/api/approvals.py 对齐） */
export interface ApprovalItem {
  id: number;
  conversation_id?: number | null;
  thread_id?: string | null;
  agent_name?: string | null;
  tool_name?: string | null;
  args_json?: string | null;
  reason?: string | null;
  status: 'pending' | 'approved' | 'rejected';
  created_at?: string | null;
}

/** 审批结果 */
export interface ApprovalDecisionResult {
  id: number;
  conversation_id?: number | null;
  thread_id?: string | null;
  tool_name?: string | null;
  status: string;
  reply?: string;
  handoff?: boolean;
  handoff_reason?: string;
  pending_approvals?: Record<string, unknown>[];
}

/** trace 回放中的检索片段（与 backend/app/api/trace.py 对齐） */
export interface TraceRetrievalChunk {
  chunk_id: number;
  document_id?: number | null;
  source?: string | null;
  score: number;
  rank_position?: number | null;
  content?: string | null;
  source_document?: string | null;
  document_title?: string | null;
}

/** trace 回放中的工具调用 */
export interface TraceToolCall {
  tool_name: string;
  is_success?: boolean;
  result_summary?: string | null;
  duration_ms?: number | null;
}

/** Trace 回放快照（GET /trace/{trace_id}） */
export interface TraceSnapshot {
  trace_id: number;
  message_id?: number | null;
  message_content?: string | null;
  intent_agent?: string | null;
  intent_confidence?: number | null;
  retrieval_query?: string | null;
  retrieval_recalled_count?: number | null;
  retrieval_top_k?: number | null;
  retrieval_duration_ms?: number | null;
  rerank_model?: string | null;
  rerank_mode?: string | null;
  rerank_duration_ms?: number | null;
  gate_decision?: string | null;
  gate_reason?: string | null;
  gate_score?: number | null;
  generation_model?: string | null;
  generation_prompt_tokens?: number | null;
  generation_completion_tokens?: number | null;
  generation_duration_ms?: number | null;
  retrieval_chunks?: TraceRetrievalChunk[];
  tool_calls?: TraceToolCall[];
  // 兼容旧字段
  spans?: TraceSpan[];
  final_answer?: string;
}

/** 观测 span（兼容旧数据） */
export interface TraceSpan {
  name: string;
  start?: number;
  end?: number;
  meta?: Record<string, unknown>;
}

/** admin 仪表盘 */
export interface AdminDashboard {
  total_conversations: number;
  today_conversations: number;
  active_conversations: number;
  total_messages: number;
  handoff_count: number;
  satisfaction: number | null;
  total_feedback: number;
  agent_distribution: { name: string; count: number }[];
}

/** admin 会话行 */
export interface AdminConversationRow {
  id: number;
  user_id?: string | null;
  agent_name?: string | null;
  status?: string | null;
  title?: string | null;
  message_count?: number | null;
  last_message_at?: string | null;
  created_at?: string | null;
}

/** admin 消息行 */
export interface AdminMessageRow {
  id: number;
  role: string;
  content: string;
  created_at?: string | null;
}

/** admin 知识库文档行 */
export interface AdminKnowledgeRow {
  id: number;
  title: string;
  file_type?: string | null;
  split_method?: string | null;
  chunk_count?: number | null;
  total_retrievals?: number | null;
  status?: string | null;
  version?: string | null;
  created_at?: string | null;
}

/** admin Agent 配置 */
export interface AdminAgentRow {
  id: number;
  name: string;
  display_name?: string | null;
  model?: string | null;
  system_prompt?: string | null;
  status?: string | null;
  retrieval_params?: Record<string, unknown> | null;
}

/** 分页列表响应 */
export interface AdminListResponse<T> {
  rows: T[];
  page?: number;
  page_size?: number;
}

/** 知识库文档（兼容旧字段的旧命名） */
export interface KnowledgeDoc {
  id: string | number;
  title: string;
  category?: string;
  updated_at?: string;
}

/** 评测指标汇总 */
export interface EvalMetrics {
  /** 生成指标：无出处率 / 拦截率 / 拒答正确率 等 */
  generation?: Record<string, number>;
  /** 检索指标：hit1 / mrr10 / ndcg5 等 */
  retrieval?: Record<string, number>;
}

/** 健康检查 */
export interface HealthResponse {
  status: string;
  agent?: string;
  version?: string;
}
