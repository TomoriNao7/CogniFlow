/* ============================================================================
   Select · 下拉选择
   基于原生 select，统一视觉，带标签。
   ========================================================================== */
import { forwardRef, type SelectHTMLAttributes, type ReactNode } from 'react';

export interface SelectOption {
  label: string;
  value: string;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: ReactNode;
  options: SelectOption[];
  error?: string;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  ({ label, options, error, className = '', id, ...rest }, ref) => {
    const selId = id ?? rest.name;
    return (
      <div className="w-full">
        {label && (
          <label htmlFor={selId} className="block text-xs font-medium text-text-soft mb-1.5">
            {label}
          </label>
        )}
        <div
          className={`flex items-center h-9 px-3 bg-card border rounded-cg-xs transition-colors ${
            error ? 'border-danger' : 'border-line focus-within:border-primary focus-within:shadow-cg-glow-primary'
          } ${className}`}
        >
          <select
            ref={ref}
            id={selId}
            className="flex-1 min-w-0 bg-transparent outline-none text-sm text-text appearance-none cursor-pointer"
            {...rest}
          >
            {options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-text-muted shrink-0 pointer-events-none">
            <path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
        {error && <p className="text-xs text-danger mt-1">{error}</p>}
      </div>
    );
  },
);

Select.displayName = 'Select';
