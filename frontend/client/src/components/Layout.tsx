/* ============================================================================
   Layout · 商城外壳
   顶部导航（Logo / 商品 / 购物车 / 订单 / 会员等级）+ 内容区 + 全局客服浮窗。
   ========================================================================== */
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { ShoppingCart, Package, MessageCircle, Home, Sparkles } from 'lucide-react';
import { Badge, ChatWidget, ToastContainer } from '@cogniflow/shared';
import { useShopStore } from '../store/shop';

const NAV = [
  { to: '/', label: '首页', icon: Home, end: true },
  { to: '/chat', label: '客服中心', icon: MessageCircle },
  { to: '/orders', label: '我的订单', icon: Package },
];

export function Layout() {
  const location = useLocation();
  const { cartCount, memberLevel } = useShopStore();
  const count = cartCount();

  return (
    <div className="min-h-screen bg-bg text-text flex flex-col">
      {/* 顶部导航 */}
      <header className="sticky top-0 z-40">
        <div className="backdrop-blur-xl bg-card/80 border-b border-line">
          <div className="max-w-6xl mx-auto px-4 h-16 flex items-center gap-4">
            <NavLink to="/" className="flex items-center gap-2 shrink-0">
              <span className="w-8 h-8 rounded-cg-sm bg-gradient-to-br from-primary to-ai text-white flex items-center justify-center shadow-cg">
                <Sparkles className="w-4 h-4" />
              </span>
              <span className="font-display font-bold text-lg tracking-tight">CogniFlow Mall</span>
            </NavLink>

            <nav className="hidden md:flex items-center gap-1 ml-4">
              {NAV.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    `flex items-center gap-1.5 px-3 py-1.5 rounded-cg-xs text-sm transition-colors ${
                      isActive
                        ? 'bg-primary-weak text-primary font-medium'
                        : 'text-text-muted hover:text-text hover:bg-bg'
                    }`
                  }
                >
                  <Icon className="w-4 h-4" />
                  {label}
                </NavLink>
              ))}
            </nav>

            <div className="flex-1" />

            <Badge tone="accent">{memberLevel}</Badge>

            <NavLink
              to="/cart"
              className={({ isActive }) =>
                `relative flex items-center gap-1.5 px-3 h-9 rounded-cg-xs border transition-colors ${
                  isActive
                    ? 'border-primary text-primary bg-primary-weak'
                    : 'border-line text-text-soft hover:border-primary/40 hover:text-text'
                }`
              }
            >
              <ShoppingCart className="w-4 h-4" />
              <span className="text-sm">购物车</span>
              <AnimatePresence>
                {count > 0 && (
                  <motion.span
                    key={count}
                    initial={{ scale: 0.6, opacity: 0 }}
                    animate={{ scale: 1, opacity: 1 }}
                    exit={{ scale: 0.6, opacity: 0 }}
                    className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-accent text-white text-[10px] font-semibold flex items-center justify-center"
                  >
                    {count}
                  </motion.span>
                )}
              </AnimatePresence>
            </NavLink>
          </div>
        </div>
      </header>

      {/* 内容区 */}
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-8">
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
          >
            <Outlet />
          </motion.div>
        </AnimatePresence>
      </main>

      <footer className="border-t border-line bg-card/60">
        <div className="max-w-6xl mx-auto px-4 py-4 text-xs text-faint flex items-center justify-between">
          <span>CogniFlow Mall · 演示商城（商品与订单为前端演示数据）</span>
          <span>AI 客服由 CogniFlow Agentic RAG 驱动</span>
        </div>
      </footer>

      {/* 全局轻提示容器 */}
      <ToastContainer />

      {/* 全局悬浮客服浮窗 */}
      <ChatWidget
        title="CogniFlow AI 客服"
        sessionKey="widget"
        quickReplies={[
          'iPhone 15 Pro 多少钱',
          '会员怎么升级 PLUS',
          '激活后能退货吗',
          '降噪耳机有什么推荐',
        ]}
        context={{
          page: location.pathname,
          member_level: memberLevel,
        }}
      />
    </div>
  );
}
