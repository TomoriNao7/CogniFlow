/* ============================================================================
   Card · 卡片容器
   支持 head / body / foot 三段结构，悬浮微动效可选。
   ========================================================================== */
import { motion } from 'framer-motion';
import type { ReactNode } from 'react';

export interface CardProps {
  title?: ReactNode;
  subtitle?: ReactNode;
  extra?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  /** 是否带悬浮光晕动效 */
  hoverable?: boolean;
  className?: string;
  bodyClassName?: string;
}

export function Card({
  title,
  subtitle,
  extra,
  children,
  footer,
  hoverable = false,
  className = '',
  bodyClassName = '',
}: CardProps) {
  const hasHead = title !== undefined || extra !== undefined;

  const content = (
    <div className="bg-card border border-line rounded-cg shadow-cg">
      {hasHead && (
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-line-soft">
          <div className="min-w-0">
            {title && <h3 className="text-sm font-semibold text-text">{title}</h3>}
            {subtitle && <p className="text-xs text-faint mt-0.5">{subtitle}</p>}
          </div>
          {extra && <div className="shrink-0">{extra}</div>}
        </div>
      )}
      <div className={`px-4 py-3 ${bodyClassName}`}>{children}</div>
      {footer && <div className="px-4 py-2.5 border-t border-line-soft bg-bg/40 rounded-b-cg">{footer}</div>}
    </div>
  );

  if (hoverable) {
    return (
      <motion.div
        whileHover={{ y: -2, boxShadow: 'var(--cg-shadow-lg)' }}
        transition={{ duration: 0.2 }}
        className={className}
      >
        {content}
      </motion.div>
    );
  }
  return <div className={className}>{content}</div>;
}
