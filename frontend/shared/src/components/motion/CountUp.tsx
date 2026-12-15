/* ============================================================================
   CountUp · 数字滚动
   进入视口/触发时从 0 滚动到目标值，用于 KPI 指标展示。
   ========================================================================== */
import { animate as motionAnimate, useInView } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';

export interface CountUpProps {
  value: number;
  /** 保留小数位 */
  decimals?: number;
  /** 前缀 */
  prefix?: string;
  /** 后缀 */
  suffix?: string;
  className?: string;
  /** 是否动画（关闭则直接显示） */
  animate?: boolean;
}

export function CountUp({ value, decimals = 0, prefix = '', suffix = '', className = '', animate = true }: CountUpProps) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, margin: '-40px' });
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    if (!animate || !inView) {
      setDisplay(value);
      return;
    }
    const controls = motionAnimate(0, value, {
      duration: 0.9,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (v) => setDisplay(v),
    });
    return () => controls.stop();
  }, [value, animate, inView]);

  return (
    <span ref={ref} className={className}>
      {prefix}
      {display.toFixed(decimals)}
      {suffix}
    </span>
  );
}
