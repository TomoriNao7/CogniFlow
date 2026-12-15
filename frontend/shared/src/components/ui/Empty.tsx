/* ============================================================================
   Empty · 空状态占位
   ========================================================================== */
import type { ReactNode } from 'react';

export interface EmptyProps {
  text?: ReactNode;
  /** 附加说明 */
  hint?: ReactNode;
  icon?: ReactNode;
}

export function Empty({ text = '暂无数据', hint, icon }: EmptyProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-6 text-center">
      <div className="text-faint">
        {icon ?? (
          <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M3 7h18M3 12h18M3 17h12" strokeLinecap="round" />
          </svg>
        )}
      </div>
      <p className="text-sm text-text-muted">{text}</p>
      {hint && <p className="text-xs text-faint">{hint}</p>}
    </div>
  );
}
