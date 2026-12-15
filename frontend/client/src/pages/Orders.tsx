/* ============================================================================
   Orders · 订单页
   订单列表 + 按订单发起客服咨询（携带 order_id 上下文）。
   ========================================================================== */
import { useState } from 'react';
import { motion } from 'framer-motion';
import { Package, MessageCircle, Truck, CheckCircle2 } from 'lucide-react';
import { Badge, Button, Card, ChatPanel, Empty } from '@cogniflow/shared';
import { useShopStore } from '../store/shop';

export function Orders() {
  const { orders, memberLevel } = useShopStore();
  const [activeOrder, setActiveOrder] = useState<string | null>(null);
  const current = orders.find((o) => o.id === activeOrder) ?? orders[0] ?? null;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="font-display text-2xl font-bold">我的订单</h1>
        <Badge tone="accent">当前等级：{memberLevel}</Badge>
      </div>

      {orders.length === 0 ? (
        <Card>
          <Empty
            text="暂无订单，去逛逛商城吧"
            icon={<Package className="w-7 h-7" />}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-5 items-start">
          <div className="lg:col-span-3 space-y-3">
            {orders.map((o, idx) => (
              <motion.div
                key={o.id}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: idx * 0.05 }}
              >
                <Card bodyClassName="p-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-text-muted">{o.id}</span>
                      <Badge tone={o.status === '待发货' ? 'warn' : o.status === '已发货' ? 'info' : 'ok'}>
                        {o.status === '待发货' ? (
                          <Package className="w-3 h-3" />
                        ) : o.status === '已发货' ? (
                          <Truck className="w-3 h-3" />
                        ) : (
                          <CheckCircle2 className="w-3 h-3" />
                        )}
                        {o.status}
                      </Badge>
                    </div>
                    <span className="text-xs text-faint">{o.createdAt}</span>
                  </div>
                  <div className="mt-3 space-y-1.5">
                    {o.items.map((it) => (
                      <div key={it.productId} className="flex items-center justify-between text-sm">
                        <span className="text-text-soft">
                          {it.name} <span className="text-faint">× {it.qty}</span>
                        </span>
                        <span className="tabular-nums text-text">¥{it.price * it.qty}</span>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 pt-3 border-t border-line-soft flex items-center justify-between">
                    <span className="text-sm text-text-muted">
                      合计 <span className="font-bold text-accent">¥{o.total}</span>
                    </span>
                    <Button
                      size="sm"
                      variant={current?.id === o.id ? 'primary' : 'default'}
                      icon={<MessageCircle className="w-3.5 h-3.5" />}
                      onClick={() => setActiveOrder(o.id)}
                    >
                      咨询这笔订单
                    </Button>
                  </div>
                </Card>
              </motion.div>
            ))}
          </div>

          <div className="lg:col-span-2 lg:sticky lg:top-24">
            <ChatPanel
              sessionKey={current ? `order-${current.id}` : 'order-none'}
              title={current ? `订单咨询：${current.id}` : '订单客服'}
              context={
                current
                  ? { page: 'orders', order_id: current.id, member_level: memberLevel }
                  : { page: 'orders', member_level: memberLevel }
              }
              quickReplies={['我的订单什么时候发货', '怎么申请退货', '可以改地址吗']}
              className="h-[560px]"
            />
          </div>
        </div>
      )}
    </div>
  );
}
