/* ============================================================================
   后端 API 客户端
   统一 base URL、错误处理，提供普通请求与 SSE 流式两种调用。
   开发期由 Vite 代理 /api → localhost:8000，生产按部署配置。
   SSE 帧格式（见 backend/app/api/sse.py）：
     id: {seq}\n
     event: {event}\n
     data: {json}\n\n
   event 名必须解析 event: 行；`: keep-alive` 为注释帧，忽略。
   ========================================================================== */
import type {
  AdminAgentRow,
  AdminConversationRow,
  AdminDashboard,
  AdminKnowledgeRow,
  AdminListResponse,
  AdminMessageRow,
  ApprovalDecisionResult,
  ApprovalItem,
  ChatRequest,
  ChatResponse,
  FeedbackRequest,
  HealthResponse,
  SseCitationData,
  SseDoneData,
  SseErrorData,
  SseHandoffData,
  SseNeedsApprovalData,
  SseStatusData,
  TraceSnapshot,
} from './types';

/** API 基础路径，构建时可用 VITE_API_BASE 覆盖 */
export const API_BASE = import.meta.env?.VITE_API_BASE ?? '/api/v1';

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers ?? {}) },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`请求失败 ${res.status}：${text || res.statusText}`);
  }
  return (await res.json()) as T;
}

/** 健康检查（后端 /health 挂在根路径，不在 /api/v1 下） */
export const apiHealth = async (): Promise<HealthResponse> => {
  const res = await fetch('/health');
  if (!res.ok) throw new Error(`健康检查失败 ${res.status}`);
  return (await res.json()) as HealthResponse;
};

/** 非流式对话 */
export const apiChat = (payload: ChatRequest) =>
  request<ChatResponse>('/chat', { method: 'POST', body: JSON.stringify(payload) });

/** 提交反馈 */
export const apiFeedback = (payload: FeedbackRequest) =>
  request<{ status: string; message_id: number; rating: string }>('/feedback', {
    method: 'POST',
    body: JSON.stringify(payload),
  });

/** 审批列表（默认 pending；status 支持 approved / rejected / all） */
export async function apiApprovals(status: string = 'pending'): Promise<ApprovalItem[]> {
  const res = await request<{ approvals: ApprovalItem[] }>(
    `/approvals?status=${encodeURIComponent(status)}`,
  );
  return res.approvals ?? [];
}

/** 批准 / 拒绝审批 */
export const apiApprove = (id: number, decision: 'approve' | 'reject') =>
  request<ApprovalDecisionResult>(`/approvals/${id}/${decision}`, { method: 'POST' });

/** Trace 回放快照 */
export const apiTrace = (traceId: number | string) => request<TraceSnapshot>(`/trace/${traceId}`);

// ── admin ─────────────────────────────────────────────────────────────
export const apiAdminDashboard = () => request<AdminDashboard>('/admin/dashboard');

export const apiAdminConversations = (page = 1, pageSize = 20, status = '') => {
  const q = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  if (status) q.set('status', status);
  return request<AdminListResponse<AdminConversationRow>>(`/admin/conversations?${q.toString()}`);
};

export const apiAdminMessages = (convId: number) =>
  request<{ conversation_id: number; messages: AdminMessageRow[] }>(
    `/admin/conversations/${convId}/messages`,
  );

export const apiAdminKnowledge = (page = 1, pageSize = 50) =>
  request<AdminListResponse<AdminKnowledgeRow>>(
    `/admin/knowledge?page=${page}&page_size=${pageSize}`,
  );

export const apiAdminKnowledgeStats = () =>
  request<{ total_documents: number; total_chunks: number; total_retrievals: number }>(
    '/admin/knowledge/stats',
  );

export const apiAdminAgents = async (): Promise<AdminAgentRow[]> => {
  const res = await request<{ agents: AdminAgentRow[] }>('/admin/agents');
  return res.agents ?? [];
};

export const apiAdminUpdateAgent = (id: number, payload: Record<string, unknown>) =>
  request<Record<string, unknown>>(`/admin/agents/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });

export const apiAdminTools = async (): Promise<{ name: string; display_name?: string }[]> => {
  const res = await request<{ tools: { name: string; display_name?: string }[] }>('/admin/tools');
  return res.tools ?? [];
};

export const apiAdminFeedbackStats = () =>
  request<{
    total: number;
    helpful: number;
    unhelpful: number;
    satisfaction_rate: number | null;
    pending_review?: number;
  }>('/admin/feedback/stats');

// ── SSE ───────────────────────────────────────────────────────────────
/**
 * SSE 流式对话回调。
 * 所有事件按 event: 行分发；done 为最终帧，error 为错误帧。
 */
export interface StreamChatHandlers {
  onStatus?: (data: SseStatusData) => void;
  onToken: (token: string) => void;
  onCitation?: (data: SseCitationData) => void;
  onNeedsApproval?: (data: SseNeedsApprovalData) => void;
  onHandoff?: (data: SseHandoffData) => void;
  onDone: (data: SseDoneData) => void;
  onError: (err: Error, data?: SseErrorData) => void;
}

/**
 * 解析一个 SSE 事件块（以空行分隔）。
 * 返回 {event, data}；注释帧或无 data 时返回 null。
 */
function parseSseBlock(block: string): { event: string; data: string } | null {
  let event = 'message';
  const dataLines: string[] = [];
  for (const rawLine of block.split('\n')) {
    const line = rawLine.replace(/\r$/, '');
    if (!line || line.startsWith(':')) continue;
    if (line.startsWith('event:')) {
      event = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (!dataLines.length) return null;
  return { event, data: dataLines.join('\n') };
}

/**
 * SSE 流式对话。返回 AbortController 以便取消。
 */
export function apiChatStream(payload: ChatRequest, handlers: StreamChatHandlers) {
  const controller = new AbortController();

  const run = async () => {
    try {
      const res = await fetch(`${API_BASE}/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new Error(`流式请求失败 ${res.status}`);
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const dispatch = (event: string, data: string) => {
        let parsed: unknown;
        try {
          parsed = JSON.parse(data);
        } catch {
          return;
        }
        switch (event) {
          case 'status':
            handlers.onStatus?.(parsed as SseStatusData);
            break;
          case 'token': {
            const content = (parsed as { content?: string }).content ?? '';
            if (content) handlers.onToken(content);
            break;
          }
          case 'citation':
            handlers.onCitation?.(parsed as SseCitationData);
            break;
          case 'needs_approval':
            handlers.onNeedsApproval?.(parsed as SseNeedsApprovalData);
            break;
          case 'handoff':
            handlers.onHandoff?.(parsed as SseHandoffData);
            break;
          case 'done':
            handlers.onDone(parsed as SseDoneData);
            break;
          case 'error': {
            const errData = parsed as SseErrorData;
            handlers.onError(new Error(errData.message || '服务异常'), errData);
            break;
          }
          default:
            // 未知事件忽略，保持向前兼容
            break;
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sep = buffer.indexOf('\n\n');
        while (sep >= 0) {
          const block = buffer.slice(0, sep);
          buffer = buffer.slice(sep + 2);
          const frame = parseSseBlock(block);
          if (frame) dispatch(frame.event, frame.data);
          sep = buffer.indexOf('\n\n');
        }
      }
      // 流结束：刷出最后一个未以空行结尾的块
      buffer = buffer.trim();
      if (buffer) {
        const frame = parseSseBlock(buffer);
        if (frame) dispatch(frame.event, frame.data);
      }
    } catch (err) {
      if ((err as Error).name === 'AbortError') {
        // 主动取消：不算错误，由调用方决定状态
        return;
      }
      handlers.onError(err as Error);
    }
  };

  run();
  return controller;
}
