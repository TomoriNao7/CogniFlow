/* ============================================================================
   Overview · 总览
   核心指标卡片 + 检索质量趋势 + 会话分布 + 系统健康。
   ========================================================================== */
import { motion } from 'framer-motion';
import {
  Bot, ClipboardCheck, MessageSquareText, TrendingUp,
  Cpu, Gauge, Activity, Zap,
} from 'lucide-react';
import { Card, Badge, CountUp, ProgressBar, type BadgeTone } from '@cogniflow/shared';

// 动态类名映射（Tailwind JIT 需完整字符串，不能动态拼接）
const TONE_BG: Record<BadgeTone, string> = {
  primary: 'bg-primary-weak',
  ai: 'bg-ai-weak',
  accent: 'bg-accent-weak',
  ok: 'bg-ok-weak',
  warn: 'bg-warn-weak',
  danger: 'bg-danger-weak',
  info: 'bg-info-weak',
  neutral: 'bg-bg-soft',
};
const TONE_TEXT: Record<BadgeTone, string> = {
  primary: 'text-primary',
  ai: 'text-ai',
  accent: 'text-accent-deep',
  ok: 'text-ok',
  warn: 'text-warn',
  danger: 'text-danger',
  info: 'text-info',
  neutral: 'text-text-muted',
};

const STATS: { key: string; label: string; value: number; suffix?: string; delta: string; tone: BadgeTone; icon: typeof Bot }[] = [
  { key: 'sessions', label: '今日会话', value: 348, delta: '+12.4%', tone: 'primary', icon: MessageSquareText },
  { key: 'answer', label: '回答通过率', value: 96.8, suffix: '%', delta: '+1.2%', tone: 'ok', icon: Bot },
  { key: 'revise', label: '质检改写', value: 27, delta: '-3.1%', tone: 'warn', icon: ClipboardCheck },
  { key: 'refuse', label: '正确拒答', value: 91.5, suffix: '%', delta: '+0.8%', tone: 'ai', icon: Zap },
];

const TREND = [
  { day: '周一', hit: 0.81, m1: 0.03 },
  { day: '周二', hit: 0.83, m1: 0.02 },
  { day: '周三', hit: 0.85, m1: 0.02 },
  { day: '周四', hit: 0.82, m1: 0.03 },
  { day: '周五', hit: 0.87, m1: 0.02 },
  { day: '周六', hit: 0.88, m1: 0.01 },
  { day: '周日', hit: 0.89, m1: 0.02 },
];

const BUCKETS = [
  { name: '售前', count: 188, pct: 54 },
  { name: '售中', count: 96, pct: 28 },
  { name: '售后', count: 64, pct: 18 },
];

export default function Overview() {
  const max = Math.max(...TREND.map((t) => t.hit));

  return (
    <div className="space-y-5">
      {/* 指标卡 */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {STATS.map((s, i) => (
          <motion.div
            key={s.key}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.06, type: 'spring', stiffness: 220, damping: 20 }}
          >
            <Card hoverable>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs text-faint mb-2">{s.label}</div>
                  <CountUp value={s.value} suffix={s.suffix} className="text-2xl font-semibold text-text" />
                </div>
                <div className={`w-9 h-9 shrink-0 rounded-cg-sm flex items-center justify-center ${TONE_BG[s.tone]}`}>
                  <s.icon className={`w-[18px] h-[18px] ${TONE_TEXT[s.tone]}`} />
                </div>
              </div>
              <div className="flex items-center gap-1 mt-3 text-xs">
                <TrendingUp className="w-3.5 h-3.5 text-primary" />
                <span className="text-primary font-medium">{s.delta}</span>
                <span className="text-faint">较昨日</span>
              </div>
            </Card>
          </motion.div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* 检索质量趋势 */}
        <Card
          title="检索质量趋势"
          extra={<Badge tone="primary">近 7 天</Badge>}
          bodyClassName="p-4"
        >
          <div className="flex items-end justify-between gap-2 h-40">
            {TREND.map((t) => (
              <div key={t.day} className="flex flex-1 flex-col items-center gap-2">
                <div className="w-full flex items-end justify-center gap-1 h-32">
                  <motion.div
                    initial={{ height: 0 }}
                    animate={{ height: `${(t.hit / max) * 100}%` }}
                    transition={{ type: 'spring', stiffness: 120, damping: 14 }}
                    className="w-2 rounded-cg-full bg-gradient-to-t from-primary/40 to-primary"
                  />
                  <motion.div
                    initial={{ height: 0 }}
                    animate={{ height: `${(t.m1 / 0.05) * 100}%` }}
                    transition={{ delay: 0.08, type: 'spring', stiffness: 120, damping: 14 }}
                    className="w-2 rounded-cg-full bg-gradient-to-t from-ai/40 to-ai"
                  />
                </div>
                <span className="text-[10px] text-faint">{t.day}</span>
              </div>
            ))}
          </div>
          <div className="flex items-center gap-4 mt-3 text-xs text-text-muted">
            <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-cg-full bg-primary" />检索命中</span>
            <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-cg-full bg-ai" />无出处率</span>
          </div>
        </Card>

        {/* 会话分布 */}
        <Card title="会话分布" extra={<Badge tone="ai">实时</Badge>} bodyClassName="p-4 space-y-4">
          {BUCKETS.map((b) => (
            <div key={b.name}>
              <div className="flex items-center justify-between text-sm mb-1.5">
                <span className="text-text-soft">{b.name}</span>
                <span className="text-faint">{b.count} 条</span>
              </div>
              <ProgressBar value={b.pct} tone="primary" />
            </div>
          ))}
          <div className="pt-2 border-t border-line-soft grid grid-cols-2 gap-3">
            <MiniMetric icon={Cpu} label="平均首响" value="1.2s" />
            <MiniMetric icon={Activity} label="质检耗时" value="3.8s" />
          </div>
        </Card>
      </div>

      {/* 系统健康 */}
      <Card title="系统健康" bodyClassName="p-5">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <HealthItem icon={Gauge} label="推理服务" tone="ok" />
          <HealthItem icon={Bot} label="生成 Agent" tone="ok" />
          <HealthItem icon={ClipboardCheck} label="规则质检" tone="ok" />
          <HealthItem icon={Activity} label="评测任务" tone="ok" />
        </div>
      </Card>
    </div>
  );
}

function MiniMetric({ icon: Icon, label, value }: { icon: typeof Cpu; label: string; value: string }) {
  return (
    <div className="flex items-center gap-2">
      <Icon className="w-4 h-4 text-text-muted" />
      <div className="min-w-0">
        <div className="text-[10px] text-faint">{label}</div>
        <div className="text-sm font-medium text-text">{value}</div>
      </div>
    </div>
  );
}

function HealthItem({ icon: Icon, label, tone }: { icon: typeof Gauge; label: string; tone: BadgeTone }) {
  return (
    <div className="flex items-center gap-3">
      <div className={`w-10 h-10 shrink-0 rounded-cg-sm flex items-center justify-center ${TONE_BG[tone]}`}>
        <Icon className={`w-5 h-5 ${TONE_TEXT[tone]}`} />
      </div>
      <div>
        <div className="text-xs text-faint">{label}</div>
        <div className="text-sm font-medium text-text flex items-center gap-1.5">
          运行中
          <span className={`w-1.5 h-1.5 rounded-cg-full ${TONE_TEXT[tone]}`} />
        </div>
      </div>
    </div>
  );
}
