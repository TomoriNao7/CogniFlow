/* ============================================================================
   Trace · Trace 回放
   选择 trace_id 后按阶段回放（检索 → 重排 → 门控 → 生成 → 质检），高亮节点。
   ========================================================================== */
import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Film, Search, Layers, ShieldCheck, Bot, ClipboardCheck } from 'lucide-react';
import { Card, Badge, Button, Empty, toast, type BadgeTone } from '@cogniflow/shared';

const TRACES = [
  { id: 'trace-9f2c1a', query: 'iPhone 15 Pro 支持以旧换新吗', span: 3120, latency: '3.12s' },
  { id: 'trace-7b04e3', query: '会员 PLUS 的权益有哪些', span: 2745, latency: '2.74s' },
  { id: 'trace-31ad58', query: '激活后的耳机能退货吗', span: 3308, latency: '3.31s' },
];

const STAGES = [
  { key: 'retrieve', icon: Search, name: '检索', note: '双路召回 + RRF 融合' },
  { key: 'rerank', icon: Layers, name: '重排', note: 'Cross-Encoder 精排截断' },
  { key: 'gate', icon: ShieldCheck, name: '门控', note: '质量门禁与改写' },
  { key: 'generate', icon: Bot, name: '生成', note: 'Agent 编排产出回答' },
  { key: 'verify', icon: ClipboardCheck, name: '质检', note: '规则校验通过/改写/拒答' },
] as const;

const DETAIL: Record<string, { items: { k: string; v: string }[] }> = {
  retrieve: { items: [{ k: '召回策略', v: '向量 + BM25 双路 RRF' }, { k: '召回条数', v: '12 → 融合后 8' }, { k: '命中 chunk', v: 'iPhone15Pro.md #产品规格' }] },
  rerank: { items: [{ k: '精排模型', v: 'cross-encoder (top-5)' }, { k: '保留', v: '3 条' }, { k: '最高分', v: '0.92' }] },
  gate: { items: [{ k: '意图档位', v: '售前·单品属性' }, { k: '改写', v: '无' }, { k: '门禁', v: '放行' }] },
  generate: { items: [{ k: 'Agent', v: 'pre_sales' }, { k: '上下文', v: '六层装配' }, { k: '回答长度', v: '168 字' }] },
  verify: { items: [{ k: '质检结果', v: 'OK' }, { k: '命中规则', v: '无' }, { k: '拦截', v: '未触发' }] },
};

export default function Trace() {
  const [active, setActive] = useState<string | null>(null);
  const [selected, setSelected] = useState(TRACES[0]);

  const current = TRACES.find((t) => t.id === selected.id) ?? TRACES[0];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      {/* 左：trace 列表 */}
      <Card title="Trace 列表" extra={<Badge tone="primary">{TRACES.length}</Badge>} bodyClassName="p-2 space-y-1.5">
        <AnimatePresence initial={false}>
          {TRACES.map((t) => (
            <motion.button
              key={t.id}
              layout
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              onClick={() => { setSelected(t); setActive(null); }}
              className={`w-full text-left p-3 rounded-cg-sm transition-colors ${
                selected.id === t.id ? 'bg-primary-weak' : 'hover:bg-bg-soft'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className={`text-xs font-medium ${selected.id === t.id ? 'text-primary' : 'text-text-muted'}`}>{t.id}</span>
                <span className="text-[10px] text-faint">{t.latency}</span>
              </div>
              <p className="text-sm text-text-soft mt-0.5 truncate">{t.query}</p>
            </motion.button>
          ))}
        </AnimatePresence>
      </Card>

      {/* 右：回放 */}
      <Card
        title="回放详情"
        extra={<Badge tone="ai">span {current.span}ms</Badge>}
        bodyClassName="p-5 space-y-5"
      >
        {/* 阶段时间线 */}
        <div className="flex items-center gap-1">
          {STAGES.map((s, i) => (
            <div key={s.key} className="flex items-center flex-1">
              <button
                onClick={() => setActive(active === s.key ? null : s.key)}
                className="flex flex-col items-center gap-1.5 group"
              >
                <motion.div
                  whileHover={{ scale: 1.08 }}
                  className={`w-11 h-11 rounded-cg-sm flex items-center justify-center border transition-colors ${
                    active === s.key
                      ? 'bg-primary border-primary text-white shadow-cg'
                      : 'bg-bg-soft border-line-soft text-text-muted group-hover:text-text'
                  }`}
                >
                  <s.icon className="w-5 h-5" />
                </motion.div>
                <span className="text-[11px] text-faint">{s.name}</span>
              </button>
              {i < STAGES.length - 1 && <div className="h-px flex-1 bg-line-soft mx-1 -mt-6" />}
            </div>
          ))}
        </div>

        <AnimatePresence mode="wait">
          {active ? (
            <motion.div
              key={active}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              className="p-4 rounded-cg-sm bg-bg-soft border border-line-soft"
            >
              <StageDetail stage={STAGES.find((s) => s.key === active)!} />
            </motion.div>
          ) : (
            <div className="p-4 rounded-cg-sm bg-bg-soft border border-line-soft">
              <Empty icon={<Film className="w-7 h-7" />} text="点击上方阶段查看明细" />
            </div>
          )}
        </AnimatePresence>

        <div className="rounded-cg-sm bg-bg-soft border border-line-soft p-4">
          <div className="text-xs font-medium text-text-muted mb-1">用户问题</div>
          <p className="text-sm text-text">{current.query}</p>
          <div className="flex gap-2 mt-3">
            <Button size="sm" variant="ghost" onClick={() => toast.info('已导出当前 trace')}>导出</Button>
            <Button size="sm" variant="default" onClick={() => setActive(null)}>重置回放</Button>
          </div>
        </div>
      </Card>
    </div>
  );
}

function StageDetail({ stage }: { stage: (typeof STAGES)[number] }) {
  const items = DETAIL[stage.key]?.items ?? [];
  return (
    <div>
      <div className="flex items-center gap-2 mb-3">
        <Badge tone="primary">{stage.name}</Badge>
        <span className="text-xs text-faint">{stage.note}</span>
      </div>
      <div className="space-y-2">
        {items.map((it) => (
          <div key={it.k} className="flex justify-between gap-4 text-sm">
            <span className="text-faint">{it.k}</span>
            <span className="text-text-soft font-medium text-right">{it.v}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// 保留类型引用，避免 BadgeTone 未使用告警（供后续扩展）
export type { BadgeTone };
