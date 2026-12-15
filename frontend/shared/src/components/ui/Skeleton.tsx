/* ============================================================================
   Skeleton · 骨架屏
   基于 shimmer 关键帧的加载占位。
   ========================================================================== */
export interface SkeletonProps {
  className?: string;
  /** 圆角样式：默认圆角 */
  rounded?: string;
}

export function Skeleton({ className = '', rounded = 'rounded-cg-xs' }: SkeletonProps) {
  return (
    <div
      className={`animate-cg-shimmer ${rounded} ${className}`}
      style={{
        backgroundImage:
          'linear-gradient(90deg, var(--cg-line-2) 25%, var(--cg-line) 37%, var(--cg-line-2) 63%)',
        backgroundSize: '200% 100%',
      }}
    />
  );
}
