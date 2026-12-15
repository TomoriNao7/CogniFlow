/* ============================================================================
   Input · 文本输入
   带 label、placeholder、错误态与可选前缀/后缀。
   ========================================================================== */
import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react';

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'prefix'> {
  label?: ReactNode;
  error?: string;
  prefix?: ReactNode;
  suffix?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, prefix, suffix, className = '', id, ...rest }, ref) => {
    const inputId = id ?? rest.name;
    return (
      <div className="w-full">
        {label && (
          <label htmlFor={inputId} className="block text-xs font-medium text-text-soft mb-1.5">
            {label}
          </label>
        )}
        <div
          className={`flex items-center gap-2 h-9 px-3 bg-card border rounded-cg-xs transition-colors ${
            error ? 'border-danger' : 'border-line focus-within:border-primary focus-within:shadow-cg-glow-primary'
          } ${className}`}
        >
          {prefix && <span className="text-text-muted shrink-0">{prefix}</span>}
          <input
            ref={ref}
            id={inputId}
            className="flex-1 min-w-0 bg-transparent outline-none text-sm text-text placeholder:text-faint"
            {...rest}
          />
          {suffix && <span className="text-text-muted shrink-0">{suffix}</span>}
        </div>
        {error && <p className="text-xs text-danger mt-1">{error}</p>}
      </div>
    );
  },
);

Input.displayName = 'Input';
