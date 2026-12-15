/* ============================================================================
   ChatWidget · 全局悬浮客服浮窗
   右下角悬浮球，点击展开抽屉式会话，复用 ChatPanel 内核。
   客户端任意页面挂载一份，即可在全局发起咨询。
   ========================================================================== */
import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { MessageCircle, X } from 'lucide-react';
import { ChatPanel } from './ChatPanel';

export interface ChatWidgetProps {
  /** 标题 */
  title?: string;
  /** 预设推荐问题 */
  quickReplies?: string[];
  /** 会话上下文（方案甲） */
  context?: Record<string, string | number | undefined>;
  /** 悬浮球位置：右下（默认） */
  position?: 'bottom-right' | 'bottom-left';
  /** 会话键：浮窗默认独立会话；如需与页面内面板共享请显式传入 */
  sessionKey?: string;
}

export function ChatWidget({
  title = 'AI 客服',
  quickReplies,
  context,
  position = 'bottom-right',
  sessionKey = 'widget',
}: ChatWidgetProps) {
  const [open, setOpen] = useState(false);

  return (
    <div
      className={`fixed z-50 ${position === 'bottom-right' ? 'bottom-6 right-6' : 'bottom-6 left-6'}`}
    >
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: 24, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 24, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 380, damping: 30 }}
            className="w-[360px] max-w-[calc(100vw-3rem)] max-h-[70vh] flex flex-col relative"
          >
            <ChatPanel
              title={title}
              quickReplies={quickReplies}
              context={context}
              sessionKey={sessionKey}
              className="h-[560px] max-h-[70vh]"
            />
            <button
              onClick={() => setOpen(false)}
              className="absolute -top-3 -right-3 w-7 h-7 rounded-full bg-card border border-line text-text-muted flex items-center justify-center shadow-cg hover:text-text"
              aria-label="收起"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      <motion.button
        whileHover={{ scale: 1.06 }}
        whileTap={{ scale: 0.94 }}
        onClick={() => setOpen((v) => !v)}
        className="w-14 h-14 rounded-full bg-primary text-white shadow-cg-lg flex items-center justify-center border border-primary-deep"
        aria-label="打开客服"
      >
        <AnimatePresence mode="wait" initial={false}>
          {open ? (
            <motion.span
              key="x"
              initial={{ rotate: -90, opacity: 0 }}
              animate={{ rotate: 0, opacity: 1 }}
              exit={{ rotate: 90, opacity: 0 }}
            >
              <X className="w-6 h-6" />
            </motion.span>
          ) : (
            <motion.span
              key="b"
              initial={{ rotate: 90, opacity: 0 }}
              animate={{ rotate: 0, opacity: 1 }}
              exit={{ rotate: -90, opacity: 0 }}
            >
              <MessageCircle className="w-6 h-6" />
            </motion.span>
          )}
        </AnimatePresence>
      </motion.button>
    </div>
  );
}
