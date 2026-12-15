/* ============================================================================
   QuickReply · 预设推荐问题
   点击直接发送，用于商品页 / 会话开场引导。
   ========================================================================== */
import { motion } from 'framer-motion';
import { ChevronRight } from 'lucide-react';

export interface QuickReplyProps {
  replies: string[];
  onPick: (text: string) => void;
  disabled?: boolean;
  /** 展示标题（默认不展示） */
  title?: string;
}

export function QuickReply({ replies, onPick, disabled, title }: QuickReplyProps) {
  if (!replies.length) return null;
  return (
    <div className="px-3 pb-2">
      {title && <p className="text-[11px] text-faint mb-2 px-1">{title}</p>}
      <div className="flex flex-wrap gap-2">
        {replies.map((r, i) => (
          <motion.button
            key={`${r}-${i}`}
            whileHover={{ y: -1, scale: 1.02 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => !disabled && onPick(r)}
            disabled={disabled}
            className="inline-flex items-center gap-1 pl-3 pr-2 py-1.5 rounded-cg-full bg-ai-weak text-ai-deep text-xs border border-ai/20 disabled:opacity-50 transition-colors hover:border-ai/40"
          >
            <span>{r}</span>
            <ChevronRight className="w-3 h-3" />
          </motion.button>
        ))}
      </div>
    </div>
  );
}
