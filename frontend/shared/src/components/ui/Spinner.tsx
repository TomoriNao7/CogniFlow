/* ============================================================================
   Spinner · 加载旋转图标
   基础动效元件，按钮 loading 等场景复用。
   ========================================================================== */
import { motion } from 'framer-motion';

export interface SpinnerProps {
  size?: number;
  className?: string;
}

export function Spinner({ size = 16, className = '' }: SpinnerProps) {
  return (
    <motion.span
      className={`inline-block rounded-full border-2 border-current border-t-transparent ${className}`}
      style={{ width: size, height: size }}
      animate={{ rotate: 360 }}
      transition={{ duration: 0.7, repeat: Infinity, ease: 'linear' }}
      aria-label="加载中"
    />
  );
}
