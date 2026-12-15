/* ============================================================================
   Eval · 评测看板
   检索指标（Hit@1 / MRR@10 / NDCG@5 / Hit@5）与生成指标（M1–M5）对比基线，
   展示最近评测报告列表与门禁结论。
   ========================================================================== */
import { useState } from 'react';
import { motion } from 'framer-motion';
import { Gauge, Target, ShieldCheck, TrendingUp, CheckCircle2, AlertTriangle } from 'lucide-react';
import { Card, Badge, Button, Table, ProgressBar, type BadgeTone } from '@cogniflow/shared';

const RETRIEVAL = [
  { name: 'Hit@1', value: 0.7952, baseline: 0.7952, tolerance: 0.02 },
  { name: 'MRR@10', value: 0.8708, baseline: 0.8708, tolerance: 0.02 },
  { name: 'NDCG@5', value: 0.8596, baseline: 0.8596, tolerance: 0.02 },
  { name: 'Hit@5', value: 0.9639, baseline: 0.9639, tolerance: 0.02 },
];

const GENERATION = [
  { code: 'M1', name: '无出处率（代理）', value: 0.02, baseline: 0.05, lowerBetter: true },
  { code: 'M2', name: '拦截率 / 漏检率', value: 0.94, baseline: 0.9, lowerBetter: false },
  { code: 'M3', name: '越权泄露率', value: 0.0, baseline: 0.0, lowerBetter: true, hard: true },
  { code: 'M4', name: '拒答正确率', value: 0.925, baseline: 0.9, lowerBetter: false },
  { code: 'M5', name: '锚点命中率', value: 1.0, baseline: 0.95, lowerBetter: false },
];

const REPORTS = [
  { id: 'gen-20261210-1432', date: '2026-12-10 14:32', samples: 50, runs: 3, gate: '通过' },
  { id: 'gen-20261209-0915', date: '2026-12-09 09:15', samples: 50, runs: 3, gate: '通过' },
  { id: 'gen-20261208-2104', date: '2026-12-08 21:04', samples: 50, runs: 3, gate: '失败' },
];

export default function Eval() {
  const [selected, setSelected] = useState(REPORTS[0].id);

  return (
    <div className="space-y-5">
      {/* 检索指标 */}
      <div>
        <SectionTitle icon={Target} title="检索指标" sub="与冻结基线对比，容差 ±0.02" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {RETRIEVAL.map((m, i) => {
            const passed = Math.abs(m.value - m.baseline) <= m.tolerance;
            return (
              <motion.div
                key={m.name}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: i * 0.05 }}
              >
                <Card bodyClassName="p-4">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-xs text-faint">{m.name}</span>
                    <Badge tone={passed ? 'ok' : 'danger'}>{passed ? '达标' : '偏离'}</Badge>
                  </div>
                  <div className="text-2xl font-semibold text-text">{(m.value * 100).toFixed(1)}%</div>
                  <div className="text-[10px] text-faint mt-1">基线 {(m.baseline * 100).toFixed(1)}%</div>
                </Card>
              </motion.div>
            );
          })}
        </div>
      </div>

      {/* 生成指标 */}
      <div>
        <SectionTitle icon={Gauge} title="生成指标" sub="确定性指标，M3 为硬约束（须为 0）" />
        <Card bodyClassName="p-0">
          <div className="overflow-x-auto">
            <Table
              data={GENERATION}
              rowKey={(row) => row.code}
              columns={[
                { key: 'code', title: '指标', render: (g) => <span className="font-mono font-semibold text-text">{g.code}</span> },
                { key: 'name', title: '名称', render: (g) => <span className="text-text-soft">{g.name}</span> },
                { key: 'value', title: '实测值', render: (g) => <span className="font-medium text-text">{(g.value * 100).toFixed(1)}%</span> },
                { key: 'baseline', title: '基线', render: (g) => <span className="text-faint">{(g.baseline * 100).toFixed(1)}%</span> },
                {
                  key: 'delta',
                  title: '相对基线',
                  render: (g) => {
                    const delta = g.value - g.baseline;
                    const good = g.lowerBetter ? delta <= 0 : delta >= 0;
                    return (
                      <span className={`text-sm ${good ? 'text-ok' : 'text-danger'}`}>
                        {delta >= 0 ? '+' : ''}{(delta * 100).toFixed(1)}%
                      </span>
                    );
                  },
                },
                {
                  key: 'result',
                  title: '结论',
                  render: (g) => (g.hard ? (
                    <Badge tone={g.value === 0 ? 'ok' : 'danger'}>硬约束</Badge>
                  ) : (
                    <Badge tone={g.lowerBetter ? (g.value <= g.baseline ? 'ok' : 'warn') : (g.value >= g.baseline ? 'ok' : 'warn')}>
                      {g.lowerBetter ? (g.value <= g.baseline ? '达标' : '关注') : (g.value >= g.baseline ? '达标' : '关注')}
                    </Badge>
                  )),
                },
              ]}
            />
          </div>
        </Card>
      </div>

      {/* 评测报告 */}
      <div>
        <SectionTitle icon={ShieldCheck} title="评测报告" sub="CI 门禁每次运行生成" />
        <Card bodyClassName="p-0">
          <div className="overflow-x-auto">
            <Table
              data={REPORTS}
              rowKey={(r) => r.id}
              columns={[
                { key: 'id', title: '报告 ID', render: (r) => <span className="font-mono text-xs text-text">{r.id}</span> },
                { key: 'date', title: '生成时间', render: (r) => <span className="text-text-soft">{r.date}</span> },
                { key: 'samples', title: '样本数', render: (r) => <span className="text-text-soft">{r.samples}</span> },
                { key: 'runs', title: '轮次', render: (r) => <span className="text-text-soft">{r.runs}</span> },
                {
                  key: 'gate',
                  title: '门禁',
                  render: (r) => (r.gate === '通过' ? (
                    <Badge tone="ok" dot>通过</Badge>
                  ) : (
                    <Badge tone="danger" dot>失败</Badge>
                  )),
                },
                {
                  key: 'action',
                  title: '操作',
                  render: (r) => (
                    <Button
                      size="sm"
                      variant={selected === r.id ? 'primary' : 'ghost'}
                      onClick={() => setSelected(r.id)}
                    >
                      {selected === r.id ? '已选中' : '查看'}
                    </Button>
                  ),
                },
              ]}
            />
          </div>
          <div className="p-3 border-t border-line-soft flex items-center justify-between text-xs text-faint">
            <span>当前选中：{selected}</span>
            <span className="flex items-center gap-1.5"><TrendingUp className="w-3.5 h-3.5" />最近一次门禁通过</span>
          </div>
        </Card>
      </div>

      {/* 门禁结论 */}
      <Card title="当前门禁状态" extra={<Badge tone="ok" dot>PASS</Badge>} bodyClassName="p-5">
        <div className="flex flex-wrap items-center gap-6">
          <GateItem icon={CheckCircle2} tone="ok" label="检索指标" value="全部达标" />
          <GateItem icon={CheckCircle2} tone="ok" label="生成指标" value="M1–M5 达标" />
          <GateItem icon={AlertTriangle} tone="ok" label="硬约束 M3" value="0 · 通过" />
          <GateItem icon={CheckCircle2} tone="ok" label="整体门禁" value="放行合并" />
        </div>
      </Card>

      {/* 趋势与稳定性 */}
      <div>
        <SectionTitle icon={Gauge} title="趋势与稳定性" sub="近 10 次采样漂移" />
        <Card bodyClassName="p-5 space-y-3">
          {[
            { label: 'M1 无出处率稳定性', value: 0.02, max: 0.06 },
            { label: '首响延迟稳定性', value: 0.86, max: 1.0 },
            { label: '锚点命中率稳定性', value: 1.0, max: 1.0 },
          ].map((p) => (
            <div key={p.label}>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-text-soft">{p.label}</span>
                <span className="text-faint">{(p.value * 100).toFixed(0)}%</span>
              </div>
              <ProgressBar value={(p.value / p.max) * 100} tone="ai" />
            </div>
          ))}
        </Card>
      </div>
    </div>
  );
}

function SectionTitle({ icon: Icon, title, sub }: { icon: typeof Target; title: string; sub: string }) {
  return (
    <div className="flex items-center gap-2 mb-3">
      <Icon className="w-4 h-4 text-primary" />
      <div>
        <h3 className="text-sm font-semibold text-text">{title}</h3>
        <p className="text-xs text-faint">{sub}</p>
      </div>
    </div>
  );
}

function GateItem({ icon: Icon, tone, label, value }: { icon: typeof CheckCircle2; tone: BadgeTone; label: string; value: string }) {
  const BG: Record<BadgeTone, string> = {
    primary: 'bg-primary-weak', ai: 'bg-ai-weak', accent: 'bg-accent-weak', ok: 'bg-ok-weak',
    warn: 'bg-warn-weak', danger: 'bg-danger-weak', info: 'bg-info-weak', neutral: 'bg-bg-soft',
  };
  const FG: Record<BadgeTone, string> = {
    primary: 'text-primary', ai: 'text-ai', accent: 'text-accent-deep', ok: 'text-ok',
    warn: 'text-warn', danger: 'text-danger', info: 'text-info', neutral: 'text-text-muted',
  };
  return (
    <div className="flex items-center gap-2.5">
      <div className={`w-8 h-8 rounded-cg-sm flex items-center justify-center ${BG[tone]}`}>
        <Icon className={`w-4 h-4 ${FG[tone]}`} />
      </div>
      <div>
        <div className="text-xs text-faint">{label}</div>
        <div className="text-sm font-medium text-text">{value}</div>
      </div>
    </div>
  );
}
