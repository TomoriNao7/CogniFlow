/* ============================================================================
   Config · 系统配置
   质检开关、检索策略、编排限流等配置项，表单化呈现。
   ========================================================================== */
import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { SlidersHorizontal, ShieldCheck, Database, Bot } from 'lucide-react';
import { Card, Badge, Button, Switch, Input, Select, ProgressBar, toast, type BadgeTone } from '@cogniflow/shared';

const QA_RULES = [
  { key: 'r1', name: '硬事实溯源', desc: '金额/百分比/时效等必须来自知识库', enabled: true },
  { key: 'r2', name: '绝对承诺检测', desc: '无依据的绝对化承诺拦截', enabled: true },
  { key: 'r3', name: '内部泄露检测', desc: '命中内部信息直接拒答', enabled: true },
  { key: 'r4', name: '无证据检测', desc: '无证据时走澄清/拒答', enabled: true },
  { key: 'r5', name: '空回答检测', desc: '空回答直接拒答', enabled: true },
];

const RETRIEVAL_STRATEGY = [
  { label: '加权融合（向量 + BM25）', value: 'weighted' },
  { label: '纯向量', value: 'vector' },
  { label: '纯 BM25', value: 'bm25' },
];

const CONTEXT_STRATEGY = [
  { label: '方案甲 · 分层注入', value: 'hierarchical' },
  { label: '方案乙 · 压缩注入', value: 'compressed' },
];

export default function Config() {
  const [qa, setQa] = useState(QA_RULES.map((r) => ({ ...r })));
  const [rewrite, setRewrite] = useState(false);
  const [maxRewrites, setMaxRewrites] = useState(1);
  const [strategy, setStrategy] = useState('weighted');
  const [rerank, setRerank] = useState(true);
  const [rrfK, setRrfK] = useState(60);
  const [topK, setTopK] = useState(8);
  const [context, setContext] = useState('hierarchical');
  const [maxSteps, setMaxSteps] = useState(6);
  const [timeoutMs, setTimeoutMs] = useState(30000);
  const [rateLimit, setRateLimit] = useState(20);

  const toggle = (i: number) => {
    setQa((prev) => prev.map((r, idx) => (idx === i ? { ...r, enabled: !r.enabled } : r)));
  };

  const onSave = () => toast.success('配置已保存，门禁将按新配置生效');

  return (
    <div className="space-y-5">
      {/* 质检配置 */}
      <div>
        <SectionTitle icon={ShieldCheck} title="答案质检" sub="生产环境仅保留规则质检，异族 judge 仅开发/CI 使用" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card title="质检规则" extra={<Badge tone="ok" dot>已启用</Badge>} bodyClassName="p-2 space-y-1.5">
            <AnimatePresence initial={false}>
              {qa.map((r, i) => (
                <motion.div
                  key={r.key}
                  layout
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  className="group flex items-center gap-3 p-3 rounded-cg-sm hover:bg-bg-soft transition-colors"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-text">{r.name}</span>
                      {r.enabled ? (
                        <Badge tone="ok" dot>启用</Badge>
                      ) : (
                        <Badge tone="neutral" dot>停用</Badge>
                      )}
                    </div>
                    <p className="text-xs text-faint mt-0.5">{r.desc}</p>
                  </div>
                  <Switch checked={r.enabled} onChange={() => toggle(i)} />
                </motion.div>
              ))}
            </AnimatePresence>
          </Card>

          <Card title="改写与重试" bodyClassName="p-5 space-y-5">
            <ToggleRow label="质检不通过时触发改写" desc="REVISE 结果自动重写一次" checked={rewrite} onChange={setRewrite} />
            <SelectRow label="最大改写次数" desc="避免无限重写死循环" value={String(maxRewrites)} onChange={(v) => setMaxRewrites(Number(v))}
              options={[
                { label: '0 次（不改写）', value: '0' },
                { label: '1 次（推荐）', value: '1' },
                { label: '2 次', value: '2' },
                { label: '3 次', value: '3' },
              ]} />
            <div className="p-3 rounded-cg-sm bg-bg-soft">
              <p className="text-xs text-faint mb-2">质检通过率（示意）</p>
              <ProgressBar value={94} tone="ok" />
              <p className="text-[10px] text-faint mt-1.5">94% 回答一次质检通过，其余触发改写或拒答</p>
            </div>
            <Button size="sm" variant="primary" onClick={onSave}>保存质检配置</Button>
          </Card>
        </div>
      </div>

      {/* 检索配置 */}
      <div>
        <SectionTitle icon={Database} title="检索策略" sub="双路并发 + RRF 融合 + Cross-Encoder 精排" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card title="融合策略" bodyClassName="p-5 space-y-5">
            <SelectRow label="检索策略" desc="P3 冻结基线：加权融合 Hit@1 0.7952" value={strategy} onChange={setStrategy} options={RETRIEVAL_STRATEGY} />
            <SelectRow label="重排模型" desc="Cross-Encoder 精排后截断" value={rerank ? 'on' : 'off'} onChange={(v) => setRerank(v === 'on')}
              options={[{ label: '启用 Cross-Encoder', value: 'on' }, { label: '关闭', value: 'off' }]} />
            <NumRow label="RRF 常数 k" desc="融合排序参数" value={rrfK} onChange={setRrfK} />
            <NumRow label="融合后条数 top-k" desc="送入生成前保留" value={topK} onChange={setTopK} />
            <Button size="sm" variant="primary" onClick={() => toast.success('检索配置已保存')}>保存检索配置</Button>
          </Card>
          <Card title="召回分布（示意）" bodyClassName="p-5 space-y-4">
            <RatioBar label="向量召回" value={0.62} tone="primary" />
            <RatioBar label="BM25 召回" value={0.38} tone="accent" />
            <div className="p-3 rounded-cg-sm bg-bg-soft">
              <p className="text-xs text-faint mb-2">向量 / BM25 加权权重</p>
              <div className="flex items-center justify-between text-sm mb-1.5">
                <span className="text-text-soft">向量权重</span><span className="font-medium text-text">0.6</span>
              </div>
              <ProgressBar value={60} tone="primary" />
              <div className="flex items-center justify-between text-sm mt-2 mb-1.5">
                <span className="text-text-soft">BM25 权重</span><span className="font-medium text-text">0.4</span>
              </div>
              <ProgressBar value={40} tone="accent" />
            </div>
            <p className="text-[10px] text-faint">说明：配置项为前端表单，真实生效值由后端 `app/config.py` 与启动环境变量决定。</p>
          </Card>
        </div>
      </div>

      {/* 编排配置 */}
      <div>
        <SectionTitle icon={Bot} title="编排与上下文" sub="方案甲 · 六层上下文分层注入" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card title="上下文装配" bodyClassName="p-5 space-y-5">
            <SelectRow label="上下文策略" desc="方案甲：分层注入，不做无关压缩" value={context} onChange={setContext} options={CONTEXT_STRATEGY} />
            <div className="space-y-2">
              {[
                { label: '会话记忆层', value: 0.9 },
                { label: '意图与历史层', value: 0.75 },
                { label: '知识检索层', value: 0.92 },
                { label: '全局约束层', value: 0.6 },
              ].map((c) => (
                <div key={c.label}>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-text-soft">{c.label}</span><span className="text-faint">{(c.value * 100).toFixed(0)}%</span>
                  </div>
                  <ProgressBar value={c.value * 100} tone="ai" />
                </div>
              ))}
            </div>
          </Card>
          <Card title="编排限流" bodyClassName="p-5 space-y-5">
            <NumRow label="最大推理步数" desc="单次会话最多步数" value={maxSteps} onChange={setMaxSteps} />
            <NumRow label="单次超时（ms）" desc="超时后中断并拒答" value={timeoutMs} onChange={setTimeoutMs} />
            <NumRow label="会话级速率限制" desc="每会话每分钟请求上限" value={rateLimit} onChange={setRateLimit} />
            <Button size="sm" variant="primary" onClick={() => toast.success('编排配置已保存')}>保存编排配置</Button>
          </Card>
        </div>
      </div>

      {/* 全局保存 */}
      <Card title="全局操作" bodyClassName="p-4 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={() => toast.info('已放弃未保存的修改')}>放弃修改</Button>
        <Button size="sm" variant="primary" onClick={onSave}>保存全部配置</Button>
      </Card>
    </div>
  );
}

function SectionTitle({ icon: Icon, title, sub }: { icon: typeof SlidersHorizontal; title: string; sub: string }) {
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

function ToggleRow({ label, desc, checked, onChange }: { label: string; desc: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-center gap-3">
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium text-text">{label}</div>
        <p className="text-xs text-faint">{desc}</p>
      </div>
      <Switch checked={checked} onChange={onChange} />
    </div>
  );
}

function SelectRow({ label, desc, value, onChange, options }: { label: string; desc: string; value: string; onChange: (v: string) => void; options: { label: string; value: string }[] }) {
  return (
    <div>
      <div className="text-sm font-medium text-text mb-0.5">{label}</div>
      <p className="text-xs text-faint mb-2">{desc}</p>
      <Select value={value} onChange={(e) => onChange(e.target.value)} options={options} />
    </div>
  );
}

function NumRow({ label, desc, value, onChange }: { label: string; desc: string; value: number; onChange: (v: number) => void }) {
  return (
    <div>
      <div className="text-sm font-medium text-text mb-0.5">{label}</div>
      <p className="text-xs text-faint mb-2">{desc}</p>
      <Input value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  );
}

function RatioBar({ label, value, tone }: { label: string; value: number; tone: BadgeTone }) {
  const BG: Record<BadgeTone, string> = {
    primary: 'bg-primary-weak', ai: 'bg-ai-weak', accent: 'bg-accent-weak', ok: 'bg-ok-weak',
    warn: 'bg-warn-weak', danger: 'bg-danger-weak', info: 'bg-info-weak', neutral: 'bg-bg-soft',
  };
  return (
    <div>
      <div className="flex justify-between text-xs mb-1.5">
        <span className="text-text-soft">{label}</span><span className="text-faint">{(value * 100).toFixed(0)}%</span>
      </div>
      <div className={`h-2 rounded-full overflow-hidden ${BG[tone]}`}>
        <motion.div className="h-full rounded-full" initial={{ width: 0 }} animate={{ width: `${value * 100}%` }} transition={{ duration: 0.6 }}
          style={{ background: 'currentColor' }} />
      </div>
    </div>
  );
}
