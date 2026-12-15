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
    <div className="min-h-screen flex bg-bg">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <Header />
        <main className="flex-1 p-5 overflow-x-hidden">
          <PageTransition key={location.pathname}>
            <Outlet />
          </PageTransition>
        </main>
      </div>
    </div>
  );
}
