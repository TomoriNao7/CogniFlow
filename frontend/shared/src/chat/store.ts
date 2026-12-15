/* ============================================================================
   会话内核 · Chat Session Store（zustand，按 sessionKey 分桶）
   管理每个面板/浮窗独立的会话：消息列表、流式发送、引用、转人工、状态帧、反馈。
   为什么分桶：客户端页面与全局浮窗可能同时存在多个会话面板，若共用一个全局
   session 会互相覆盖（发消息串台、消息列表错乱）。每个 sessionKey 一组独立状态。
   ========================================================================== */
import { create } from 'zustand';
import { apiChatStream, apiFeedback } from '../api/client';
import type { ChatContext, SseDoneData } from '../api/types';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  /** 是否流式生成中 */
  streaming?: boolean;
  /** 是否被拒答/转人工 */
  handoff?: boolean;
  /** 反馈：positive / negative / none（旧命名，保持 UI 兼容） */
  feedback?: 'positive' | 'negative' | 'none';
  /** 后端消息 id；SSE 路径当前不落库消息，有值才可提交反馈 */
  messageId?: number;
  /** 回答引用（来自 citation 帧） */
  citations?: { chunk_id?: number; score?: number; rank?: number }[];
  createdAt: number;
}

export interface ChatStatus {
  /** 当前处理阶段文案（status 帧 detail / 意图路由） */
  detail: string;
  intent?: string;
  agent?: string;
  /** 是否处于三档路由的 clarify / handoff */
  decision?: string;
}

export interface ChatSession {
  sessionKey: string;
  /** 真实会话 id；0 表示尚未建立 */
  conversationId: number;
  messages: ChatMessage[];
  /** 当前会话上下文（方案甲） */
  context: ChatContext;
  quickReplies: string[];
  sending: boolean;
  handoff: boolean;
  handoffReason: string;
  error: string | null;
  /** 流式过程状态 */
  status: ChatStatus;
}

interface ChatStore {
  sessions: Record<string, ChatSession>;
  /** 初始化/更新一个会话（同一 sessionKey 已有消息时不重置消息） */
  init: (
    opts?: Partial<Pick<ChatSession, 'sessionKey' | 'conversationId' | 'context' | 'quickReplies'>>,
  ) => void;
  /** 发送用户消息并流式获取回答 */
  send: (sessionKey: string, text: string) => void;
  /** 追加一条本地消息（不触发后端） */
  pushMessage: (sessionKey: string, msg: ChatMessage) => void;
  setQuickReplies: (sessionKey: string, replies: string[]) => void;
  setContext: (sessionKey: string, context: ChatContext) => void;
  setHandoff: (sessionKey: string, handoff: boolean) => void;
  /** 清除消息（保留 conversationId，可续聊同一会话；传 resetConversation 则新开会话） */
  clear: (sessionKey: string, resetConversation?: boolean) => void;
  /** 取消当前请求 */
  abort: (sessionKey: string) => void;
}

const DEFAULT_KEY = 'default';

/**
 * 每个 sessionKey 的空会话对象（按需创建并缓存）。
 * 必须缓存：zustand 选择器每次返回新对象会破坏快照稳定性，
 * 导致 React 判定「无限更新」而把页面挂死（ChatPanel 首次挂载时触发）。
 */
const emptyCache = new Map<string, ChatSession>();

export const emptySession = (sessionKey: string): ChatSession => {
  let cached = emptyCache.get(sessionKey);
  if (!cached) {
    cached = {
      sessionKey,
      conversationId: 0,
      messages: [],
      context: {},
      quickReplies: [],
      sending: false,
      handoff: false,
      handoffReason: '',
      error: null,
      status: { detail: '' },
    };
    emptyCache.set(sessionKey, cached);
  }
  return cached;
};

export const useChatStore = create<ChatStore>((set, get) => ({
  sessions: {},

  init: (opts = {}) =>
    set((s) => {
      const key = opts.sessionKey ?? DEFAULT_KEY;
      const existing = s.sessions[key];
      if (existing) {
        // 已有会话：仅刷新上下文/预设问题/会话 id，不动消息
        return {
          sessions: {
            ...s.sessions,
            [key]: {
              ...existing,
              context: opts.context ?? existing.context,
              quickReplies: opts.quickReplies ?? existing.quickReplies,
              conversationId: opts.conversationId ?? existing.conversationId,
            },
          },
        };
      }
      return {
        sessions: {
          ...s.sessions,
          [key]: {
            ...emptySession(key),
            conversationId: opts.conversationId ?? 0,
            context: opts.context ?? {},
            quickReplies: opts.quickReplies ?? [],
          },
        },
      };
    }),

  pushMessage: (sessionKey, msg) =>
    set((s) => {
      const sess = s.sessions[sessionKey] ?? emptySession(sessionKey);
      return {
        sessions: {
          ...s.sessions,
          [sessionKey]: { ...sess, messages: [...sess.messages, msg] },
        },
      };
    }),

  setQuickReplies: (sessionKey, replies) =>
    set((s) => {
      const sess = s.sessions[sessionKey] ?? emptySession(sessionKey);
      return { sessions: { ...s.sessions, [sessionKey]: { ...sess, quickReplies: replies } } };
    }),

  setContext: (sessionKey, context) =>
    set((s) => {
      const sess = s.sessions[sessionKey] ?? emptySession(sessionKey);
      return { sessions: { ...s.sessions, [sessionKey]: { ...sess, context } } };
    }),

  setHandoff: (sessionKey, handoff) =>
    set((s) => {
      const sess = s.sessions[sessionKey] ?? emptySession(sessionKey);
      return { sessions: { ...s.sessions, [sessionKey]: { ...sess, handoff } } };
    }),

  clear: (sessionKey, resetConversation = false) =>
    set((s) => {
      const sess = s.sessions[sessionKey] ?? emptySession(sessionKey);
      return {
        sessions: {
          ...s.sessions,
          [sessionKey]: {
            ...sess,
            messages: [],
            error: null,
            sending: false,
            handoff: false,
            handoffReason: '',
            status: { detail: '' },
            conversationId: resetConversation ? 0 : sess.conversationId,
          },
        },
      };
    }),

  abort: (sessionKey) => {
    const ctrl = pendingControllers.get(sessionKey);
    if (ctrl) {
      ctrl.abort();
      pendingControllers.delete(sessionKey);
    }
    get();
  },

  send: (sessionKey, text) => {
    const sess = get().sessions[sessionKey];
    if (!sess || !text.trim() || sess.sending || sess.handoff) return;

    const now = Date.now();
    const userMsg: ChatMessage = {
      id: `m-${now}-u-${++msgSeq}`,
      role: 'user',
      content: text,
      createdAt: now,
    };
    const assistantMsg: ChatMessage = {
      id: `m-${now}-a-${++msgSeq}`,
      role: 'assistant',
      content: '',
      streaming: true,
      citations: [],
      createdAt: now,
    };
    const assistantId = assistantMsg.id;

    /** 只更新指定 sessionKey 的指定助手消息，避免不同面板串台 */
    const patchAssistant = (patch: Partial<ChatMessage>) =>
      set((s) => {
        const cur = s.sessions[sessionKey];
        if (!cur) return {};
        return {
          sessions: {
            ...s.sessions,
            [sessionKey]: {
              ...cur,
              messages: cur.messages.map((m) => (m.id === assistantId ? { ...m, ...patch } : m)),
            },
          },
        };
      });

    set((s) => ({
      sessions: {
        ...s.sessions,
        [sessionKey]: {
          ...sess,
          messages: [...sess.messages, userMsg, assistantMsg],
          sending: true,
          error: null,
          status: { detail: '正在连接…' },
        },
      },
    }));

    const { conversationId, context } = sess;

    const ctrl = apiChatStream(
      { conversation_id: conversationId, message: text, context },
      {
        onStatus: (st) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  status: {
                    detail: st.detail || '正在处理…',
                    intent: st.intent ?? cur.status.intent,
                    agent: st.agent ?? cur.status.agent,
                    decision: st.decision ?? cur.status.decision,
                  },
                },
              },
            };
          });
        },
        onToken: (token) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  messages: cur.messages.map((m) =>
                    m.id === assistantId ? { ...m, content: m.content + token } : m,
                  ),
                },
              },
            };
          });
        },
        onCitation: (c) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  messages: cur.messages.map((m) =>
                    m.id === assistantId
                      ? { ...m, citations: [...(m.citations ?? []), c] }
                      : m,
                  ),
                },
              },
            };
          });
        },
        onHandoff: (h) => {
          patchAssistant({ handoff: true });
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  handoff: true,
                  handoffReason: h.reason ?? cur.handoffReason,
                },
              },
            };
          });
        },
        onNeedsApproval: (a) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  handoff: true,
                  handoffReason: 'pending_approval',
                  status: { ...cur.status, detail: a.message || '等待人工审批' },
                },
              },
            };
          });
        },
        onDone: (done: SseDoneData) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            const finalReply = done.reply || '';
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  conversationId: done.conversation_id ?? cur.conversationId,
                  handoff: done.handoff ?? cur.handoff,
                  handoffReason: done.handoff_reason ?? cur.handoffReason,
                  sending: false,
                  status: { detail: '' },
                  messages: cur.messages.map((m) =>
                    m.id === assistantId
                      ? {
                          ...m,
                          streaming: false,
                          content: finalReply || m.content,
                          handoff: m.handoff || done.handoff,
                        }
                      : m,
                  ),
                },
              },
            };
          });
          pendingControllers.delete(sessionKey);
        },
        onError: (err) => {
          set((s) => {
            const cur = s.sessions[sessionKey];
            if (!cur) return {};
            return {
              sessions: {
                ...s.sessions,
                [sessionKey]: {
                  ...cur,
                  sending: false,
                  error: err.message,
                  status: { detail: '' },
                  messages: cur.messages.map((m) =>
                    m.id === assistantId
                      ? {
                          ...m,
                          streaming: false,
                          content: m.content || `出错了：${err.message}`,
                        }
                      : m,
                  ),
                },
              },
            };
          });
          pendingControllers.delete(sessionKey);
        },
      },
    );

    pendingControllers.set(sessionKey, ctrl);
  },
}));

/** 每个 sessionKey 的请求控制器，用于取消 */
const pendingControllers = new Map<string, AbortController>();
let msgSeq = 0;

/** 取消指定会话的流式请求 */
export const abortChat = (sessionKey: string = DEFAULT_KEY) => {
  const ctrl = pendingControllers.get(sessionKey);
  if (ctrl) {
    ctrl.abort();
    pendingControllers.delete(sessionKey);
  }
};

/**
 * 提交反馈。
 * SSE 路径当前不落库消息（无 message_id），因此只有消息带 messageId 时才调后端；
 * 否则只更新本地 UI 状态（避免外键错误）。
 */
export async function submitFeedback(
  sessionKey: string,
  messageId: number | undefined,
  rating: 'positive' | 'negative',
): Promise<void> {
  useChatStore.setState((s) => {
    const cur = s.sessions[sessionKey];
    if (!cur) return {};
    const msgs = [...cur.messages];
    for (let i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].role === 'assistant') {
        msgs[i] = { ...msgs[i], feedback: rating };
        break;
      }
    }
    return { sessions: { ...s.sessions, [sessionKey]: { ...cur, messages: msgs } } };
  });
  if (messageId) {
    await apiFeedback({
      message_id: messageId,
      rating: rating === 'positive' ? 'helpful' : 'not_helpful',
    });
  }
}

/** 选择器：取某个 sessionKey 的会话状态（不存在则返回空会话，不自动写入 store） */
export const selectSession = (sessionKey: string) => (s: { sessions: Record<string, ChatSession> }) =>
  s.sessions[sessionKey] ?? emptySession(sessionKey);
