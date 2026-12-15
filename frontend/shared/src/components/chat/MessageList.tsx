/* ============================================================================
   MessageList · 消息列表
   自动滚动到底部，流式期间跟随；含消息过渡与打字指示。
   ========================================================================== */
import { useEffect, useRef } from 'react';
import { AnimatePresence } from 'framer-motion';
import type { ChatMessage } from '../../chat/store';
import { ChatBubble, TypingIndicator } from './ChatBubble';

export interface MessageListProps {
  messages: ChatMessage[];
  /** 是否正在等待首个 token（无内容但 sending） */
  waiting?: boolean;
}

export function MessageList({ messages, waiting }: MessageListProps) {
  const endRef = useRef<HTMLDivElement>(null);
  const lastStreaming = messages.some((m) => m.streaming);

  useEffect(() => {
    // 流式期间持续跟随；非流式时只在末尾消息变化时滚动
    if (lastStreaming || waiting) {
      endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages, lastStreaming, waiting]);

  return (
    <div className="flex-1 overflow-y-auto px-3 py-4 space-y-4">
      <AnimatePresence initial={false}>
        {messages.map((m) => (
          <ChatBubble key={m.id} message={m} />
        ))}
      </AnimatePresence>
      {waiting && <TypingIndicator />}
      <div ref={endRef} />
    </div>
  );
}
