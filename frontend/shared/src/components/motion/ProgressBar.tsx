/* ============================================================================
   ProgressBar · 动画进度条
   用于评测指标、加载进度、检索命中比例等。
   ========================================================================== */
import { motion } from 'framer-motion';

export interface ProgressBarProps {
  /** 0-100 */
  value: number;
  tone?: 'primary' | 'ai' | 'accent' | 'ok' | 'warn' | 'danger';
  height?: number;
  className?: string;
  /** 是否显示数值 */
  showLabel?: boolean;
}

const toneMap = {
  primary: 'bg-primary',
  ai: 'bg-ai',
  accent: 'bg-accent',
  ok: 'bg-ok',
  warn: 'bg-warn',
  danger: 'bg-danger',
};

export function ProgressBar({ value, tone = 'primary', height = 8, className = '', showLabel = false }: ProgressBarProps) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={`w-full ${className}`}>
      <div
        className="w-full bg-line-soft rounded-cg-full overflow-hidden"
        style={{ height }}
      >
        <motion.div
          className={`h-full rounded-cg-full ${toneMap[tone]}`}
          initial={{ width: 0 }}
          animate={{ width: `${clamped}%` }}
          transition={{ type: 'spring', stiffness: 120, damping: 20 }}
        />
      </div>
      {showLabel && <div className="text-xs text-text-muted mt-1 text-right">{clamped.toFixed(1)}%</div>}
    </div>
  );
}
