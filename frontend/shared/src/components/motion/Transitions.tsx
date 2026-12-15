/* ============================================================================
   动效基础包装
   统一路由/区块进入、列表错峰、数字滚动、打字机等复用动效。
   ========================================================================== */
import { motion, type Variants } from 'framer-motion';
import type { ReactNode } from 'react';

/** 页面/区块进入：淡入 + 上移 */
export const pageVariants: Variants = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -8 },
};

const transition = { duration: 0.3, ease: [0.22, 1, 0.36, 1] as const };

export interface FadeUpProps {
  children: ReactNode;
  /** 延迟（秒） */
  delay?: number;
  className?: string;
}

/** 通用淡入上移包装 */
export function FadeUp({ children, delay = 0, className = '' }: FadeUpProps) {
  return (
    <motion.div
      className={className}
      variants={pageVariants}
      animate="animate"
      initial="initial"
      transition={{ ...transition, delay }}
    >
      {children}
    </motion.div>
  );
}

/** 从右侧滑入 */
export function SlideInRight({ children, delay = 0, className = '' }: FadeUpProps) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, x: 24 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ ...transition, delay }}
    >
      {children}
    </motion.div>
  );
}

/** 列表容器：子项错峰进入 */
export interface StaggerProps {
  children: ReactNode;
  className?: string;
  /** 子项间隔 */
  stagger?: number;
  /** 子项起始延迟 */
  delay?: number;
}

export function Stagger({ children, className = '', stagger = 0.06, delay = 0 }: StaggerProps) {
  return (
    <motion.div
      className={className}
      initial="initial"
      animate="animate"
      variants={{ initial: {}, animate: { transition: { staggerChildren: stagger } } }}
      transition={{ delay }}
    >
      {children}
    </motion.div>
  );
}

/** 列表项：错峰进入子项 */
export const staggerItem: Variants = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0, transition: transition },
};

export function StaggerItem({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <motion.div className={className} variants={staggerItem}>
      {children}
    </motion.div>
  );
}
