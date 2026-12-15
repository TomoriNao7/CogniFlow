/* ============================================================================
   Table · 数据表格
   简洁横向条带 + 圆角容器，支持列定义与空态。
   ========================================================================== */
import type { ReactNode } from 'react';
import { Empty } from './Empty';

export interface TableColumn<T> {
  key: string;
  title: ReactNode;
  render?: (row: T, index: number) => ReactNode;
  /** 单元格样式类名，如对齐、宽度 */
  className?: string;
}

export interface TableProps<T> {
  columns: TableColumn<T>[];
  data: T[];
  rowKey?: (row: T, index: number) => string;
  /** 骨架加载态：显示 N 行骨架 */
  loading?: boolean;
  emptyText?: string;
}

export function Table<T extends object>({ columns, data, rowKey, loading, emptyText = '暂无数据' }: TableProps<T>) {
  return (
    <div className="bg-card border border-line rounded-cg overflow-hidden">
      <div className="overflow-x-auto">
        <table className="min-w-full">
          <thead>
            <tr className="bg-bg">
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`px-4 py-2.5 text-left text-xs font-medium text-text-muted whitespace-nowrap ${col.className ?? ''}`}
                >
                  {col.title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading &&
              Array.from({ length: 5 }).map((_, i) => (
                <tr key={`sk-${i}`} className="border-t border-line-soft">
                  {columns.map((col) => (
                    <td key={col.key} className="px-4 py-3">
                      <div className="h-4 rounded-cg-xs animate-cg-shimmer" style={{ backgroundImage: 'linear-gradient(90deg,var(--cg-line-2) 25%,var(--cg-line) 37%,var(--cg-line-2) 63%)', backgroundSize: '200% 100%' }} />
                    </td>
                  ))}
                </tr>
              ))}
            {!loading &&
              data.length === 0 && (
                <tr>
                  <td colSpan={columns.length} className="px-4 py-10">
                    <Empty text={emptyText} />
                  </td>
                </tr>
              )}
            {!loading &&
              data.map((row, index) => (
                <tr
                  key={rowKey ? rowKey(row, index) : index}
                  className="border-t border-line-soft transition-colors hover:bg-bg/60"
                >
                  {columns.map((col) => (
                    <td key={col.key} className={`px-4 py-3 text-sm text-text ${col.className ?? ''}`}>
                      {col.render ? col.render(row, index) : String((row as Record<string, unknown>)[col.key] ?? '')}
                    </td>
                  ))}
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
