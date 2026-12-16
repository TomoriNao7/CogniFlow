/* ============================================================================
   AdminLayout · 后台整体框架
   左侧导航 + 顶部栏 + 内容区，内容区随路由切换带进入动效。
   ========================================================================== */
import { Outlet, useLocation } from 'react-router-dom';
import { PageTransition } from '@cogniflow/shared';
import { Sidebar } from './Sidebar';
import { Header } from './Header';

export default function AdminLayout() {
  const location = useLocation();
  return (
    /* 外层锁视口高度：滚动只发生在内容区，左侧菜单与顶部栏保持固定 */
    <div className="h-screen flex bg-bg overflow-hidden">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0 min-h-0">
        <Header />
        <main className="flex-1 p-5 overflow-y-auto overflow-x-hidden">
          <PageTransition key={location.pathname}>
            <Outlet />
          </PageTransition>
        </main>
      </div>
    </div>
  );
}
