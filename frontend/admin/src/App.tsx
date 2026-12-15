/* ============================================================================
   App · admin 路由
   登录 + 七块后台页面，受 ProtectedRoute 保护。
   注意：BrowserRouter 由 main.tsx 提供，此处不再嵌套。
   ========================================================================== */
import { Routes, Route, Navigate } from 'react-router-dom';
import { useAuthStore } from './store/authStore';
import { ToastContainer } from '@cogniflow/shared';
import AdminLayout from './components/layout/AdminLayout';
import Login from './pages/Login';
import Overview from './pages/Overview';
import Conversations from './pages/Conversations';
import Approvals from './pages/Approvals';
import Trace from './pages/Trace';
import Knowledge from './pages/Knowledge';
import Eval from './pages/Eval';
import Config from './pages/Config';

function ProtectedRoute({ children }: { children: JSX.Element }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  return isAuthenticated ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <>
      <ToastContainer />
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<ProtectedRoute><AdminLayout /></ProtectedRoute>}>
          <Route index element={<Overview />} />
          <Route path="conversations" element={<Conversations />} />
          <Route path="approvals" element={<Approvals />} />
          <Route path="trace" element={<Trace />} />
          <Route path="knowledge" element={<Knowledge />} />
          <Route path="eval" element={<Eval />} />
          <Route path="config" element={<Config />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
