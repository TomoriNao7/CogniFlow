/* ============================================================================
   client 应用入口：路由表
   商城页面（首页 / 商品详情 / 购物车 / 订单）+ 全局悬浮客服浮窗。
   ========================================================================== */
import { Routes, Route } from 'react-router-dom';
import { Layout } from './components/Layout';
import { Home } from './pages/Home';
import { ProductDetail } from './pages/ProductDetail';
import { CartPage } from './pages/Cart';
import { Orders } from './pages/Orders';
import { ChatPage } from './pages/ChatPage';

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="product/:id" element={<ProductDetail />} />
        <Route path="cart" element={<CartPage />} />
        <Route path="orders" element={<Orders />} />
        <Route path="chat" element={<ChatPage />} />
      </Route>
    </Routes>
  );
}
