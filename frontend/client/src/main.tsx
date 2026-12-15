/* ============================================================================
   client 入口：挂载 token + 全局样式 + 路由。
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
