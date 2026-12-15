/* ============================================================================
   Button · 按钮
   变体：primary(主色) / ai(辅色) / default / ghost / danger / success
   自带按压回弹动效，loading 态显示 Spinner。
   ========================================================================== */
import { forwardRef, type ReactNode } from 'react';
import { motion, type HTMLMotionProps } from 'framer-motion';
import { Spinner } from './Spinner';

export type ButtonVariant = 'primary' | 'ai' | 'default' | 'ghost' | 'danger' | 'success';
export type ButtonSize = 'sm' | 'md' | 'lg';

export interface ButtonProps extends Omit<HTMLMotionProps<'button'>, 'ref' | 'children'> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: ReactNode;
  children?: ReactNode;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary: 'bg-primary text-white border-primary hover:bg-primary-deep',
  ai: 'bg-ai text-white border-ai hover:bg-ai-deep',
  default: 'bg-card text-text-soft border-line hover:bg-bg hover:border-text-faint',
  ghost: 'bg-transparent text-text-soft border-transparent hover:bg-bg',
  danger: 'bg-card text-danger border-danger/40 hover:bg-danger-weak',
  success: 'bg-ok text-white border-ok hover:bg-ok/90',
};

const sizeClasses: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs gap-1.5',
  md: 'h-9 px-4 text-sm gap-2',
  lg: 'h-11 px-6 text-base gap-2',
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { variant = 'default', size = 'md', loading, icon, children, className = '', disabled, ...rest },
    ref,
  ) => {
    return (
      <motion.button
        ref={ref}
        whileTap={{ scale: 0.96 }}
        transition={{ duration: 0.1 }}
        className={`inline-flex items-center justify-center rounded-cg-xs font-medium border transition-colors ${variantClasses[variant]} ${sizeClasses[size]} ${disabled || loading ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer'} ${className}`}
        disabled={disabled || loading}
        {...rest}
      >
        {loading ? <Spinner /> : icon}
        {children}
      </motion.button>
    );
  },
);

Button.displayName = 'Button';
