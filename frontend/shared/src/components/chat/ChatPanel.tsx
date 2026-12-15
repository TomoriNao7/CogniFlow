/* ============================================================================
   ChatPanel · 内嵌会话面板
   用于客户端各业务页面内嵌的客服会话区域。
   组装消息列表 + 预设问题 + 输入框，绑定会话内核（按 sessionKey 取独立会话）。
   ========================================================================== */
import { useEffect } from 'react';
import { useChatStore, submitFeedback, selectSession, emptySession } from '../../chat/store';
import { MessageList } from './MessageList';
import { ChatInput } from './ChatInput';
import { QuickReply } from './QuickReply';
import { FeedbackButtons, HandoffNotice } from './HandoffNotice';

export interface ChatPanelProps {
  /** 标题 */
  title?: string;
  /** 预设推荐问题 */
  quickReplies?: string[];
  /** 会话上下文（方案甲） */
  context?: Record<string, string | number | undefined>;
  /** 会话键：多面板隔离，每个 key 一组独立会话 */
  sessionKey?: string;
  className?: string;
}

export function ChatPanel({
  title = 'AI 客服',
  quickReplies,
  context,
  sessionKey = 'default',
  className = '',
}: ChatPanelProps) {
  const session = useChatStore(selectSession(sessionKey));
  const { messages, sending, handoff, status, quickReplies: storeReplies } = session;

  // 初始化会话：同一 sessionKey 不重置已有消息
  useEffect(() => {
    useChatStore.getState().init({
      sessionKey,
      context,
      quickReplies: quickReplies ?? [],
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionKey, JSON.stringify(context)]);

  const replies = quickReplies ?? storeReplies;
  const lastAssistant = messages.filter((m) => m.role === 'assistant').slice(-1)[0];
  const waiting =
    sending && messages.some((m) => m.role === 'assistant' && m.streaming && !m.content);

  return (
    <div
      className={`bg-card border border-line rounded-cg shadow-cg flex flex-col overflow-hidden ${className}`}
    >
      {/* 头部 */}
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-line-soft bg-gradient-to-r from-ai-weak to-card">
        <div className="flex items-center gap-2 min-w-0">
          <span className="w-2 h-2 rounded-full bg-ai animate-cg-pulse" />
          <h3 className="text-sm font-semibold text-text truncate">{title}</h3>
        </div>
        {lastAssistant && !lastAssistant.streaming && lastAssistant.content && !handoff && (
          <FeedbackButtons
            feedback={lastAssistant.feedback}
            onRate={(rating) =>
              void submitFeedback(sessionKey, lastAssistant.messageId, rating)
            }
          />
        )}
      </div>

      {/* 处理状态条 */}
      {sending && status.detail && (
        <div className="px-4 py-1.5 text-[11px] text-ai-deep bg-ai-weak/60 border-b border-line-soft">
          {status.detail}
        </div>
      )}

      {/* 消息区 */}
      <MessageList messages={messages} waiting={waiting} />

      {handoff && <HandoffNotice />}

      {/* 预设问题 */}
      <QuickReply
        replies={replies}
        onPick={(t) => useChatStore.getState().send(sessionKey, t)}
        disabled={sending || handoff}
      />

      {/* 输入区 */}
      <ChatInput
        onSend={(t) => useChatStore.getState().send(sessionKey, t)}
        disabled={sending || handoff}
      />
    </div>
  );
}

export { emptySession };
