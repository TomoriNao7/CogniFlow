/* ============================================================================
   Approvals · 审批中心
   高风险操作待审批列表 + 批准/拒绝操作（本地模拟审批）。
   ========================================================================== */
import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ClipboardCheck, Check, X, Clock } from 'lucide-react';
import { Card, Button, Badge, Empty, toast, type BadgeTone } from '@cogniflow/shared';

interface Approval {
  id: string;
  type: '改价' | '退款' | '补偿' | '改单';
  request: string;
  amount: string;
  applicant: string;
  reason: string;
}

const INITIAL: Approval[] = [
  { id: 'A-301', type: '退款', request: '订单 #8821 全额退款', amount: '¥ 1,299', applicant: '客服-小周', reason: '商品质量问题，用户已提供照片凭证' },
  { id: 'A-302', type: '改价', request: '订单 #8834 价格修正', amount: '¥ 300', applicant: '客服-阿明', reason: '促销价与结算价不一致，差额补偿' },
  { id: 'A-303', type: '补偿', request: '延迟发货补偿券', amount: '¥ 50', applicant: '客服-小林', reason: '物流延迟超过承诺时效' },
  { id: 'A-304', type: '改单', request: '订单 #8840 更换商品', amount: '¥ 0', applicant: '客服-阿芳', reason: '用户误下单，协商更换型号' },
];

const TYPE_TONE: Record<Approval['type'], BadgeTone> = {
  退款: 'warn',
  改价: 'primary',
  补偿: 'ai',
  改单: 'ok',
};

export default function Approvals() {
  const [list, setList] = useState(INITIAL);

  const decide = (item: Approval, approve: boolean) => {
    setList((l) => l.filter((x) => x.id !== item.id));
    toast[approve ? 'success' : 'warning'](
      approve ? `已批准：${item.id}（${item.request}）` : `已拒绝：${item.id}`,
    );
  };

  return (
    <div className="space-y-5">
      <Card
        title="待审批操作"
        extra={<Badge tone={list.length ? 'warn' : 'ok'}>{list.length} 项待处理</Badge>}
        bodyClassName="p-2 space-y-1.5"
      >
        <AnimatePresence initial={false}>
          {list.map((item) => (
            <motion.div
              key={item.id}
              layout
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, x: 40, transition: { duration: 0.2 } }}
              className="p-4 rounded-cg-sm bg-bg-soft border border-line-soft"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1.5">
                    <Badge tone={TYPE_TONE[item.type]}>{item.type}</Badge>
                    <span className="text-xs font-medium text-text-muted">{item.id}</span>
                    <span className="flex items-center gap-1 text-[10px] text-faint">
                      <Clock className="w-3 h-3" />刚刚
                    </span>
                  </div>
                  <p className="text-sm text-text font-medium">{item.request}</p>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mt-1.5 text-xs">
                    <span className="text-faint">申请人：<span className="text-text-soft">{item.applicant}</span></span>
                    <span className="text-faint">金额：<span className="text-text-soft font-medium">{item.amount}</span></span>
                  </div>
                  <p className="text-xs text-text-muted mt-1.5">{item.reason}</p>
                </div>
                <div className="flex gap-2 shrink-0">
                  <Button size="sm" variant="success" onClick={() => decide(item, true)}>
                    <Check className="w-4 h-4" />批准
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => decide(item, false)}>
                    <X className="w-4 h-4" />拒绝
                  </Button>
                </div>
              </div>
            </motion.div>
          ))}
        </AnimatePresence>
        {list.length === 0 && <Empty icon={<ClipboardCheck className="w-7 h-7" />} text="全部审批已处理" />}
      </Card>

      <Card bodyClassName="p-5">
        <p className="text-xs text-faint leading-relaxed">
          审批为高风险操作的人工把关环节。回答由规则质检兜底，涉及改价、退款、补偿、改单等动作必须先经审批通过才执行，
          避免模型越权直接操作业务。
        </p>
      </Card>
    </div>
  );
}
