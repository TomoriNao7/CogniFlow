/* ============================================================================
   Badge · 徽标 / 状态标签
   语义色：primary / ai / accent / ok / warn / danger / info / neutral
   ========================================================================== */
import type { ReactNode } from 'react';

export type BadgeTone = 'primary' | 'ai' | 'accent' | 'ok' | 'warn' | 'danger' | 'info' | 'neutral';

export interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  /** 是否带圆点前缀 */
  dot?: boolean;
  className?: string;
}

const toneClasses: Record<BadgeTone, string> = {
  primary: 'bg-primary-weak text-primary',
  ai: 'bg-ai-weak text-ai-deep',
  accent: 'bg-accent-weak text-accent-deep',
  ok: 'bg-ok-weak text-ok',
  warn: 'bg-warn-weak text-warn',
  danger: 'bg-danger-weak text-danger',
  info: 'bg-info-weak text-info',
  neutral: 'bg-bg text-text-muted',
};

export function Badge({ tone = 'neutral', children, dot = false, className = '' }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-cg-full text-xs font-medium leading-none whitespace-nowrap ${toneClasses[tone]} ${className}`}
    >
      {dot && <span className="w-1.5 h-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}
