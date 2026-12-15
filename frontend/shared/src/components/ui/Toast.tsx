/* ============================================================================
   Toast · 全局轻提示
   基于一个全局容器 + zustand store，在任意位置调用 toast.success(...) 等。
   ========================================================================== */
import { AnimatePresence, motion } from 'framer-motion';
import { create } from 'zustand';
import { CheckCircle2, AlertTriangle, Info, XCircle, X } from 'lucide-react';

export type ToastType = 'success' | 'error' | 'warning' | 'info';

interface ToastItem {
  id: number;
  type: ToastType;
  message: string;
}

interface ToastStore {
  toasts: ToastItem[];
  push: (type: ToastType, message: string) => void;
  remove: (id: number) => void;
}

let seed = 0;

const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push: (type, message) => {
    const id = ++seed;
    set((s) => ({ toasts: [...s.toasts, { id, type, message }] }));
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 3200);
  },
  remove: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

/** 命令式 API，任意组件/非组件代码中调用 */
export const toast = {
  success: (message: string) => useToastStore.getState().push('success', message),
  error: (message: string) => useToastStore.getState().push('error', message),
  warning: (message: string) => useToastStore.getState().push('warning', message),
  info: (message: string) => useToastStore.getState().push('info', message),
};

const icons = {
  success: CheckCircle2,
  error: XCircle,
  warning: AlertTriangle,
  info: Info,
};

const tones = {
  success: { ring: 'border-ok/40', icon: 'text-ok', bar: 'bg-ok' },
  error: { ring: 'border-danger/40', icon: 'text-danger', bar: 'bg-danger' },
  warning: { ring: 'border-warn/40', icon: 'text-warn', bar: 'bg-warn' },
  info: { ring: 'border-info/40', icon: 'text-info', bar: 'bg-info' },
};

/** Toast 容器，放在应用根节点 */
export function ToastContainer() {
  const { toasts, remove } = useToastStore();
  return (
    <div className="fixed top-5 right-5 z-[100] flex flex-col gap-2 pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => {
          const Icon = icons[t.type];
          const tone = tones[t.type];
          return (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, x: 24, scale: 0.96 }}
              animate={{ opacity: 1, x: 0, scale: 1 }}
              exit={{ opacity: 0, x: 24, scale: 0.96 }}
              transition={{ type: 'spring', stiffness: 400, damping: 30 }}
              className={`relative flex items-center gap-2.5 pl-3 pr-3 py-2.5 bg-card border rounded-cg-sm shadow-cg pointer-events-auto ${tone.ring}`}
            >
              <span className={`absolute left-0 top-0 bottom-0 w-1 rounded-l-cg-sm ${tone.bar}`} />
              <Icon className={`w-4 h-4 shrink-0 ${tone.icon}`} />
              <span className="text-sm text-text">{t.message}</span>
              <button onClick={() => remove(t.id)} className="text-faint hover:text-text ml-1" aria-label="关闭">
                <X className="w-3.5 h-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
