/* ============================================================================
   HandoffNotice · 转人工提示
   当会话转人工时，在消息区显示提示条。
   ========================================================================== */
import { motion } from 'framer-motion';
import { Headset } from 'lucide-react';

export interface HandoffNoticeProps {
  /** 转人工文案，默认"已为您转接人工客服" */
  text?: string;
}

export function HandoffNotice({ text = '已为您转接人工客服，请稍候' }: HandoffNoticeProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex items-center gap-2 px-4 py-2.5 mx-3 rounded-cg-sm bg-warn-weak text-warn border border-warn/30"
    >
      <Headset className="w-4 h-4" />
      <span className="text-xs">{text}</span>
    </motion.div>
  );
}

/** 反馈按钮组：点赞 / 点踩 */
export function FeedbackButtons({
  feedback,
  onRate,
}: {
  feedback?: 'positive' | 'negative' | 'none';
  onRate: (rating: 'positive' | 'negative') => void;
}) {
  return (
    <div className="flex items-center gap-1">
      <button
        onClick={() => onRate('positive')}
        className={`px-2 py-1 rounded-cg-xs text-[11px] border transition-colors ${
          feedback === 'positive' ? 'border-ok text-ok bg-ok-weak' : 'border-line text-faint hover:text-ok'
        }`}
      >
        👍 有帮助
      </button>
      <button
        onClick={() => onRate('negative')}
        className={`px-2 py-1 rounded-cg-xs text-[11px] border transition-colors ${
          feedback === 'negative' ? 'border-danger text-danger bg-danger-weak' : 'border-line text-faint hover:text-danger'
        }`}
      >
        👎 需改进
      </button>
    </div>
  );
}
