/* ============================================================================
   Knowledge · 知识库
   文档列表 + 元数据/可见性/切分预览，展示索引层结构。
   ========================================================================== */
import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { BookOpen, Database, Eye, Clock, FileText, ChevronRight } from 'lucide-react';
import { Card, Badge, Button, Empty, Modal, type BadgeTone } from '@cogniflow/shared';

interface Doc {
  id: string;
  name: string;
  category: string;
  chunks: number;
  version: string;
  visible: boolean;
  updated: string;
}

const DOCS: Doc[] = [
  { id: 'd-01', name: 'iPhone15Pro.md', category: '单品属性', chunks: 24, version: 'v3', visible: true, updated: '2026-12-09' },
  { id: 'd-02', name: '会员PLUS权益.md', category: '政策条款', chunks: 18, version: 'v2', visible: true, updated: '2026-12-08' },
  { id: 'd-03', name: '售后退换货流程.md', category: '售后流程', chunks: 31, version: 'v4', visible: true, updated: '2026-12-10' },
  { id: 'd-04', name: '双十一促销规则.md', category: '促销与券', chunks: 15, version: 'v2', visible: false, updated: '2026-11-20' },
  { id: 'd-05', name: '跨实体对比规则.md', category: '跨实体规则', chunks: 22, version: 'v1', visible: true, updated: '2026-12-05' },
];

const CAT_TONE: Record<string, BadgeTone> = {
  单品属性: 'primary',
  政策条款: 'ai',
  售后流程: 'warn',
  促销与券: 'ok',
  跨实体规则: 'neutral',
};

export default function Knowledge() {
  const [list] = useState(DOCS);
  const [detail, setDetail] = useState<Doc | null>(null);

  return (
    <div className="space-y-5">
      {/* 索引概览 */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard icon={FileText} label="文档总数" value={`${list.length}`} />
        <StatCard icon={Database} label="切分块数" value={`${list.reduce((a, d) => a + d.chunks, 0)}`} />
        <StatCard icon={Eye} label="可见文档" value={`${list.filter((d) => d.visible).length}`} />
        <StatCard icon={Clock} label="最近索引" value="2026-12-10" />
      </div>

      <Card title="文档管理" extra={<Badge tone="primary">结构化切分</Badge>} bodyClassName="p-2 space-y-1.5">
        <AnimatePresence initial={false}>
          {list.map((d) => (
            <motion.div
              key={d.id}
              layout
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="group p-3 rounded-cg-sm hover:bg-bg-soft transition-colors flex items-center gap-3"
            >
              <div className="w-9 h-9 shrink-0 rounded-cg-sm bg-primary-weak flex items-center justify-center">
                <BookOpen className="w-5 h-5 text-primary" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-sm font-medium text-text">{d.name}</span>
                  <Badge tone={CAT_TONE[d.category] ?? 'neutral'}>{d.category}</Badge>
                  {d.visible ? (
                    <Badge tone="ok" dot>可见</Badge>
                  ) : (
                    <Badge tone="neutral" dot>隐藏</Badge>
                  )}
                </div>
                <p className="text-[10px] text-faint mt-0.5">
                  {d.chunks} 块 · {d.version} · 更新 {d.updated}
                </p>
              </div>
              <button
                onClick={() => setDetail(d)}
                className="p-1.5 text-faint hover:text-primary opacity-0 group-hover:opacity-100 transition-all"
              >
                <ChevronRight className="w-5 h-5" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </Card>

      <Modal open={!!detail} onClose={() => setDetail(null)} title="切分预览">
        {detail && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 text-sm">
              <DetailItem k="文档名称" v={detail.name} />
              <DetailItem k="分类" v={detail.category} />
              <DetailItem k="切分块数" v={`${detail.chunks} 块`} />
              <DetailItem k="版本" v={detail.version} />
            </div>
            <div className="rounded-cg-sm bg-bg-soft p-3 text-xs text-text-muted font-mono overflow-auto max-h-56">
              {Array.from({ length: Math.min(4, detail.chunks) }).map((_, i) => (
                <div key={i} className="border-b border-line-soft py-1.5 last:border-0">
                  <span className="text-faint">chunk-{i + 1}</span>
                  <span className="text-text-soft ml-2">{detail.name} · 章节 {i + 1} 内容片段…</span>
                </div>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setDetail(null)}>关闭</Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

function StatCard({ icon: Icon, label, value }: { icon: typeof FileText; label: string; value: string }) {
  return (
    <Card bodyClassName="p-4">
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-cg-sm bg-ai-weak flex items-center justify-center">
          <Icon className="w-5 h-5 text-ai" />
        </div>
        <div>
          <div className="text-xs text-faint">{label}</div>
          <div className="text-lg font-semibold text-text">{value}</div>
        </div>
      </div>
    </Card>
  );
}

function DetailItem({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-faint">{k}</span>
      <span className="text-text-soft font-medium text-right">{v}</span>
    </div>
  );
}
