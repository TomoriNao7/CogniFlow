/* ============================================================================
   ChatBubble · 聊天气泡
   用户右侧主色、助手左侧青绿，支持流式光标与转人工标记。
   ========================================================================== */
import { AnimatePresence, motion } from 'framer-motion';
import { Bot, User } from 'lucide-react';
import type { ChatMessage } from '../../chat/store';

export interface ChatBubbleProps {
  message: ChatMessage;
}

export function ChatBubble({ message }: ChatBubbleProps) {
  const isUser = message.role === 'user';
  return (
    <motion.div
      initial={{ opacity: 0, y: 8, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
      className={`flex gap-2 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
    >
      {!isUser && (
        <div className="w-7 h-7 shrink-0 rounded-full bg-ai-weak flex items-center justify-center text-ai">
          <Bot className="w-4 h-4" />
        </div>
      )}
      <div className={`flex flex-col max-w-[78%] ${isUser ? 'items-end' : 'items-start'}`}>
        <div
          className={`px-3.5 py-2.5 text-sm leading-relaxed whitespace-pre-wrap rounded-cg ${
            isUser
              ? 'bg-primary text-white rounded-cg-sm-r'
              : message.handoff
                ? 'bg-warn-weak text-warn border border-warn/30'
                : 'bg-card border border-line text-text rounded-cg-sm-l'
          }`}
          style={isUser ? { borderBottomRightRadius: '6px' } : { borderBottomLeftRadius: '6px' }}
        >
          {message.content || (message.streaming && !isUser ? '' : '')}
          {message.streaming && !isUser && <span className="inline-block w-0.5 h-4 bg-ai ml-0.5 animate-cg-pulse align-middle" />}
        </div>
        {!isUser && message.feedback && (
          <div className="text-[10px] text-faint mt-1">
            {message.feedback === 'positive' ? '👍 有帮助' : '👎 需改进'}
          </div>
        )}
        {!isUser && !!message.citations?.length && (
          <div className="flex flex-wrap gap-1 mt-1">
            {message.citations.map((c, i) => (
              <span
                key={`${c.chunk_id ?? i}-${i}`}
                className="text-[10px] px-1.5 py-0.5 rounded-cg-xs bg-info-weak text-info border border-info/20"
                title={`score ${c.score ?? '-'} · rank ${c.rank ?? '-'}`}
              >
                出处 {i + 1}
              </span>
            ))}
          </div>
        )}
      </div>
      {isUser && (
        <div className="w-7 h-7 shrink-0 rounded-full bg-primary-weak flex items-center justify-center text-primary">
          <User className="w-4 h-4" />
        </div>
      )}
    </motion.div>
  );
}

/** 打字指示：三个跳动的点，助手未开始输出时显示 */
export function TypingIndicator() {
  return (
    <div className="flex gap-2">
      <div className="w-7 h-7 shrink-0 rounded-full bg-ai-weak flex items-center justify-center text-ai">
        <Bot className="w-4 h-4" />
      </div>
      <div className="px-4 py-3.5 rounded-cg-sm-l bg-card border border-line flex items-center gap-1.5">
        {[0, 1, 2].map((i) => (
          <motion.span
            key={i}
            className="w-1.5 h-1.5 rounded-full bg-ai"
            animate={{ opacity: [0.3, 1, 0.3], y: [0, -3, 0] }}
            transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15 }}
          />
        ))}
      </div>
    </div>
  );
}

/** 列表过渡包裹（外部用 AnimatePresence） */
export { AnimatePresence };
