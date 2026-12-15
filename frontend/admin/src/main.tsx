/* ============================================================================
   admin 后台入口
   挂载全局样式（token + Tailwind 分层）与路由。
   ========================================================================== */
import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import '@cogniflow/shared/styles/tokens.css';
import '@cogniflow/shared/styles/global.css';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
