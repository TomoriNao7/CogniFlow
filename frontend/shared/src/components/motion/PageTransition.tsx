/* ============================================================================
   PageTransition · 路由/区块切换动效
   包裹内容，切换时淡入上移 + 高度自适应。
   ========================================================================== */
import { AnimatePresence, motion } from 'framer-motion';
import type { ReactNode } from 'react';

export interface PageTransitionProps {
  children: ReactNode;
  /** 唯一 key，切换时触发过渡 */
  key?: string | number;
  className?: string;
}

export function PageTransition({ children, key, className = '' }: PageTransitionProps) {
  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={key}
        className={className}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -8 }}
        transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
      >
        {children}
      </motion.div>
    </AnimatePresence>
  );
}
