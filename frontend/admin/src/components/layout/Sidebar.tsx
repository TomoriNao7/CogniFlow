/* ============================================================================
   Sidebar · 左侧导航
   七块后台页面入口，悬浮高亮 + 左侧指示条，可折叠。
   ========================================================================== */
import { useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  LayoutDashboard,
  MessageSquareText,
  ClipboardCheck,
  Film,
  BookOpen,
  Gauge,
  Settings,
  ChevronLeft,
  ChevronRight,
  Sparkles,
} from 'lucide-react';

const MENU = [
  { to: '/', icon: LayoutDashboard, label: '总览', desc: '核心指标与趋势' },
  { to: '/conversations', icon: MessageSquareText, label: '会话工作台', desc: '实时会话与反馈' },
  { to: '/approvals', icon: ClipboardCheck, label: '审批中心', desc: '高风险操作审批' },
  { to: '/trace', icon: Film, label: 'Trace 回放', desc: '链路与检索观测' },
  { to: '/knowledge', icon: BookOpen, label: '知识库', desc: '文档与切分' },
  { to: '/eval', icon: Gauge, label: '评测看板', desc: '检索/生成指标' },
  { to: '/config', icon: Settings, label: '配置', desc: '运行参数' },
];

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const location = useLocation();

  return (
    <aside
      className="flex flex-col h-screen border-r border-line bg-card transition-[width] duration-200"
      style={{ width: collapsed ? 68 : 232 }}
    >
      {/* Logo */}
      <div className="flex items-center gap-2.5 h-14 px-4 border-b border-line-soft">
        <motion.div
          whileHover={{ rotate: 60 }}
          transition={{ type: 'spring', stiffness: 300, damping: 15 }}
          className="w-8 h-8 shrink-0 rounded-cg-xs bg-gradient-to-br from-primary to-ai flex items-center justify-center shadow-cg"
        >
          <Sparkles className="w-4 h-4 text-white" />
        </motion.div>
        {!collapsed && (
          <div className="leading-tight">
            <div className="text-sm font-semibold text-text">CogniFlow</div>
            <div className="text-[10px] text-faint">运营控制台</div>
          </div>
        )}
      </div>

      {/* 菜单 */}
      <nav className="flex-1 py-3 px-2 space-y-0.5 overflow-y-auto">
        {MENU.map((item) => {
          const isActive = location.pathname === item.to || (item.to !== '/' && location.pathname.startsWith(item.to));
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className="relative flex items-center gap-3 px-3 py-2.5 rounded-cg-sm text-sm transition-colors group"
            >
              {isActive && (
                <motion.span
                  layoutId="sidebar-active"
                  className="absolute inset-y-2 left-0 w-1 rounded-cg-full bg-primary"
                  transition={{ type: 'spring', stiffness: 400, damping: 32 }}
                />
              )}
              <span
                className={`relative z-10 shrink-0 ${isActive ? 'text-primary' : 'text-text-muted group-hover:text-text-soft'}`}
              >
                <item.icon className="w-[18px] h-[18px]" />
              </span>
              {!collapsed && (
                <span className="relative z-10 flex flex-col min-w-0">
                  <span className={isActive ? 'text-text font-medium' : 'text-text-soft'}>{item.label}</span>
                  <span className="text-[10px] text-faint truncate">{item.desc}</span>
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* 折叠按钮 */}
      <button
        onClick={() => setCollapsed((v) => !v)}
        className="flex items-center justify-center h-10 border-t border-line-soft text-text-muted hover:text-text hover:bg-bg transition-colors"
        aria-label="折叠侧栏"
      >
        {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
      </button>
    </aside>
  );
}
