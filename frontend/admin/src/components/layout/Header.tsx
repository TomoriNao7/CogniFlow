/* ============================================================================
   Header · 顶部栏
   当前页面标题 + 用户信息与登出。
   ========================================================================== */
import { LogOut, UserRound } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import { Badge } from '@cogniflow/shared';

const TITLES: Record<string, string> = {
  '/': '总览',
  '/conversations': '会话工作台',
  '/approvals': '审批中心',
  '/trace': 'Trace 回放',
  '/knowledge': '知识库',
  '/eval': '评测看板',
  '/config': '配置',
};

export function Header() {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const location = useLocation();
  const title = TITLES[location.pathname] ?? 'CogniFlow';

  return (
    <header className="flex items-center justify-between h-14 px-6 border-b border-line bg-card">
      <div className="flex items-center gap-2">
        <h1 className="text-sm font-semibold text-text">{title}</h1>
        <span className="text-xs text-faint">/ 运营控制台</span>
      </div>
      <div className="flex items-center gap-3">
        <Badge tone="ai" dot>
          规则质检已启用
        </Badge>
        <div className="flex items-center gap-2 text-sm text-text-soft">
          <UserRound className="w-4 h-4 text-text-muted" />
          <span>{user?.username ?? 'Admin'}</span>
        </div>
        <button
          onClick={logout}
          className="p-1.5 rounded-cg-xs text-text-muted hover:text-danger hover:bg-danger-weak transition-colors"
          aria-label="登出"
        >
          <LogOut className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}
