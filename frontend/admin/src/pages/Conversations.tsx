/* ============================================================================
   Conversations · 会话工作台
   测试对话（内嵌 ChatPanel）+ 会话反馈列表。
   ========================================================================== */
import { useState } from 'react';
import { motion } from 'framer-motion';
import { MessageSquareText, Trash2 } from 'lucide-react';
import { Card, Button, Empty, Badge, toast, ChatPanel } from '@cogniflow/shared';

const SESSIONS = [
  { id: 'S-2041', user: '预购 iPhone 15 Pro 的发货时间', status: 'answered', feedback: 1, time: '14:32' },
  { id: 'S-2040', user: '会员积分怎么兑换优惠券', status: 'revised', feedback: 1, time: '14:08' },
  { id: 'S-2039', user: '激活过的耳机能退货吗', status: 'refused', feedback: 0, time: '13:51' },
  { id: 'S-2038', user: '这个促销能不能叠加使用', status: 'answered', feedback: 0, time: '13:22' },
];

const STATUS_TONE: Record<string, 'ok' | 'warn' | 'ai'> = {
  answered: 'ok',
  revised: 'warn',
  refused: 'ai',
};

export default function Conversations() {
  const [sessions, setSessions] = useState(SESSIONS);

  const remove = (id: string) => {
    setSessions((list) => list.filter((s) => s.id !== id));
    toast.info('已清除该会话');
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      {/* 左：测试对话 */}
      <Card
        title="对话测试"
        extra={<Badge tone="ai">规则质检实时生效</Badge>}
        bodyClassName="p-0 flex-1 min-h-[600px] flex flex-col"
      >
        <ChatPanel
          sessionKey="admin-test"
          title="客服会话测试"
          quickReplies={['iPhone 15 Pro 的价格', '会员怎么升级 PLUS', '激活后能退货吗', '退货运费谁承担']}
        />
      </Card>

      {/* 右：会话列表 */}
      <Card
        title="会话记录"
        extra={<Badge tone="primary">{sessions.length}</Badge>}
        bodyClassName="p-2 space-y-1.5"
        footer={
          <Button variant="ghost" size="sm" className="w-full" onClick={() => toast.info('反馈汇总已记录')}>
            查看反馈汇总
          </Button>
        }
      >
        {sessions.length === 0 && <Empty icon={<MessageSquareText className="w-7 h-7" />} text="暂无会话" />}
        {sessions.map((s) => (
          <motion.div
            key={s.id}
            layout
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="group p-3 rounded-cg-sm hover:bg-bg-soft transition-colors cursor-pointer"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-xs font-medium text-text-muted">{s.id}</span>
                  <Badge tone={STATUS_TONE[s.status]}>{s.status}</Badge>
                </div>
                <p className="text-sm text-text-soft truncate">{s.user}</p>
                <p className="text-[10px] text-faint mt-0.5">{s.time} · 反馈 {s.feedback}</p>
              </div>
              <button
                onClick={() => remove(s.id)}
                className="p-1 text-faint hover:text-danger opacity-0 group-hover:opacity-100 transition-all"
                aria-label="删除会话"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </motion.div>
        ))}
      </Card>
    </div>
  );
}
