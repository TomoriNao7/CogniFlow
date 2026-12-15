/* ============================================================================
   ChatPage · 客服中心
   整页会话面板 + 会员等级切换（演示会员体系），会话可清空重开。
   ========================================================================== */
import { useState } from 'react';
import { motion } from 'framer-motion';
import { MessageCircle, Sparkles, RotateCcw } from 'lucide-react';
import { Badge, Button, Card, ChatPanel, useChatStore } from '@cogniflow/shared';
import { useShopStore } from '../store/shop';

const LEVELS = ['普通会员', '银卡会员', '金卡会员', 'PLUS 会员'];

export function ChatPage() {
  const { memberLevel, setMemberLevel } = useShopStore();
  const [sessionKey, setSessionKey] = useState('chat-center');
  const clear = useChatStore((s) => s.clear);

  const newSession = () => {
    clear(sessionKey, true);
    setSessionKey(`chat-center-${Date.now()}`);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="lg:col-span-2"
      >
        <ChatPanel
          sessionKey={sessionKey}
          title="CogniFlow 客服中心"
          className="h-[72vh] min-h-[520px]"
          context={{ page: 'chat_center', member_level: memberLevel }}
          quickReplies={[
            'iPhone 15 Pro 多少钱',
            '会员怎么升级 PLUS',
            '激活后能退货吗',
            '退货运费谁承担',
            '耳机推荐',
          ]}
        />
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.08 }}
        className="space-y-4"
      >
        <Card
          title="会员身份（演示）"
          extra={<Badge tone="ai">方案甲 · page_context</Badge>}
        >
          <p className="text-xs text-text-muted leading-relaxed mb-3">
            选择的会员等级会随请求的 <code className="text-[11px] bg-bg px-1 rounded">context</code>{' '}
            传给后端，用于回答与会员相关的个性化问题。
          </p>
          <div className="flex flex-col gap-2">
            {LEVELS.map((lv) => (
              <button
                key={lv}
                onClick={() => setMemberLevel(lv)}
                className={`flex items-center justify-between px-3 h-10 rounded-cg-xs border text-sm transition-colors ${
                  memberLevel === lv
                    ? 'border-primary bg-primary-weak text-primary font-medium'
                    : 'border-line bg-card text-text-soft hover:border-primary/40'
                }`}
              >
                {lv}
                {memberLevel === lv && <Sparkles className="w-4 h-4" />}
              </button>
            ))}
          </div>
        </Card>

        <Card title="会话控制">
          <Button variant="default" icon={<RotateCcw className="w-4 h-4" />} onClick={newSession} className="w-full">
            清空并开启新会话
          </Button>
          <p className="text-xs text-faint mt-2 leading-relaxed">
            每次对话的引用来源会展示在回答气泡下方；未接入人工时为自动应答。
          </p>
        </Card>

        <Card title="能力提示">
          <ul className="text-xs text-text-muted space-y-1.5 leading-relaxed">
            <li>· 支持商品参数、促销、政策条款、售后流程咨询</li>
            <li>· 低置信度时自动转人工</li>
            <li>· 生成后触发质检（Answer Verify）</li>
          </ul>
        </Card>
      </motion.div>
    </div>
  );
}
