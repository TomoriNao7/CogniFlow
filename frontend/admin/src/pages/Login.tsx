/* ============================================================================
   Login · 后台登录
   浅色品牌登录页，左侧品牌区 + 右侧表单，无载体设计（本地登录态）。
   ========================================================================== */
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Bot, Eye, EyeOff, Sparkles } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { Button, Input, ToastContainer, toast } from '@cogniflow/shared';

export default function Login() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!username) {
      toast.error('请输入用户名');
      return;
    }
    login(username, password);
    toast.success('登录成功');
    navigate('/');
  };

  return (
    <div className="min-h-screen flex bg-bg">
      {/* 品牌区 */}
      <div className="hidden lg:flex flex-col justify-between w-[44%] p-10 bg-gradient-to-br from-primary to-ai relative overflow-hidden">
        <div className="absolute inset-0 opacity-20 cg-grid" />
        <div className="relative flex items-center gap-2.5 text-white">
          <div className="w-9 h-9 rounded-cg-xs bg-white/20 flex items-center justify-center backdrop-blur">
            <Sparkles className="w-5 h-5" />
          </div>
          <span className="text-base font-semibold">CogniFlow</span>
        </div>
        <div className="relative space-y-4 text-white">
          <h2 className="text-2xl font-semibold leading-snug">
            Agentic RAG<br />客服 Agent 运营控制台
          </h2>
          <p className="text-sm text-white/80 max-w-sm">
            规则质检 + 确定性评测 + CI 门禁，让每一次回答可观测、可回放、可度量。
          </p>
          <div className="flex flex-wrap gap-2 pt-2">
            {['总览', '会话工作台', '审批中心', 'Trace 回放', '知识库', '评测看板', '配置'].map((t) => (
              <span key={t} className="px-3 py-1.5 rounded-cg-full bg-white/15 text-xs backdrop-blur">
                {t}
              </span>
            ))}
          </div>
        </div>
        <div className="relative text-white/60 text-xs">规则质检 · 生成评测 · 门禁</div>
      </div>

      {/* 表单区 */}
      <div className="flex-1 flex items-center justify-center p-6">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="w-full max-w-sm bg-card border border-line rounded-cg shadow-cg-lg p-7"
        >
          <div className="flex flex-col items-center gap-2 mb-6 lg:hidden">
            <div className="w-11 h-11 rounded-cg-xs bg-gradient-to-br from-primary to-ai flex items-center justify-center text-white">
              <Bot className="w-6 h-6" />
            </div>
            <h1 className="text-lg font-semibold text-text">CogniFlow</h1>
          </div>

          <h2 className="text-lg font-semibold text-text mb-1">欢迎回来</h2>
          <p className="text-sm text-faint mb-6">登录运营控制台，管理客服与评测</p>

          <form onSubmit={handleSubmit} className="flex flex-col gap-4">
            <Input
              label="用户名"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="请输入用户名"
              autoFocus
            />
            <div>
              <Input
                label="密码"
                type={showPwd ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="请输入密码"
                suffix={
                  <button
                    type="button"
                    onClick={() => setShowPwd((v) => !v)}
                    className="text-text-muted hover:text-text"
                  >
                    {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                }
              />
            </div>
            <Button type="submit" variant="primary" size="lg" className="w-full">
              登录
            </Button>
          </form>
        </motion.div>
      </div>
      <ToastContainer />
    </div>
  );
}
