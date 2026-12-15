/* ============================================================================
   Cart · 购物车页
   列表 + 数量增减 + 结算（生成订单）；右侧内嵌客服（携带 cart_count 上下文）。
   ========================================================================== */
import { Link, useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Trash2, Minus, Plus, ShoppingCart, ArrowRight } from 'lucide-react';
import { Button, Card, ChatPanel, Empty, Badge, toast } from '@cogniflow/shared';
import { cartProduct, useShopStore } from '../store/shop';

export function CartPage() {
  const navigate = useNavigate();
  const { cart, setQty, removeFromCart, cartTotal, checkout, memberLevel } = useShopStore();
  const total = cartTotal();
  const entries = cart.map((item) => ({ item, product: cartProduct(item) }));

  const handleCheckout = () => {
    const order = checkout();
    if (!order) {
      toast.error('购物车为空');
      return;
    }
    toast.success(`下单成功，订单号 ${order.id}`);
    navigate('/orders');
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="font-display text-2xl font-bold">购物车</h1>
        <Badge tone="accent">当前等级：{memberLevel}</Badge>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-5 items-start">
        <div className="lg:col-span-3 space-y-3">
          {entries.length === 0 ? (
            <Card>
              <Empty
                text="购物车还是空的"
                icon={<ShoppingCart className="w-7 h-7" />}
              />
              <div className="text-center pb-2">
                <Link to="/">
                  <Button variant="primary">去逛逛</Button>
                </Link>
              </div>
            </Card>
          ) : (
            <AnimatePresence initial={false}>
              {entries.map(({ item, product }) =>
                product ? (
                  <motion.div
                    key={item.productId}
                    layout
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, x: -20 }}
                  >
                    <Card bodyClassName="p-4">
                      <div className="flex items-center gap-4">
                        <Link
                          to={`/product/${product.id}`}
                          className="w-16 h-16 rounded-cg-sm bg-bg border border-line-soft flex items-center justify-center text-3xl shrink-0"
                        >
                          {product.emoji}
                        </Link>
                        <div className="flex-1 min-w-0">
                          <Link to={`/product/${product.id}`} className="font-medium text-text hover:text-primary">
                            {product.name}
                          </Link>
                          <div className="text-xs text-faint mt-0.5">{product.tagline}</div>
                        </div>
                        <div className="flex items-center gap-2">
                          <Button
                            size="sm"
                            variant="ghost"
                            className="w-8 px-0"
                            onClick={() => setQty(item.productId, item.qty - 1)}
                          >
                            <Minus className="w-3.5 h-3.5" />
                          </Button>
                          <span className="w-8 text-center text-sm font-medium tabular-nums">{item.qty}</span>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="w-8 px-0"
                            onClick={() => setQty(item.productId, item.qty + 1)}
                          >
                            <Plus className="w-3.5 h-3.5" />
                          </Button>
                        </div>
                        <div className="w-20 text-right font-semibold text-accent tabular-nums">
                          ¥{product.price * item.qty}
                        </div>
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<Trash2 className="w-3.5 h-3.5" />}
                          onClick={() => removeFromCart(item.productId)}
                        />
                      </div>
                    </Card>
                  </motion.div>
                ) : null,
              )}
            </AnimatePresence>
          )}

          {entries.length > 0 && (
            <Card bodyClassName="p-4">
              <div className="flex items-center justify-between">
                <div className="text-sm text-text-muted">
                  共 <span className="font-semibold text-text">{entries.reduce((n, e) => n + e.item.qty, 0)}</span> 件
                </div>
                <div className="flex items-center gap-4">
                  <div className="text-sm text-text-muted">
                    合计 <span className="text-xl font-bold text-accent">¥{total}</span>
                  </div>
                  <Button variant="primary" icon={<ArrowRight className="w-4 h-4" />} onClick={handleCheckout}>
                    去结算
                  </Button>
                </div>
              </div>
            </Card>
          )}
        </div>

        <div className="lg:col-span-2 lg:sticky lg:top-24">
          <ChatPanel
            sessionKey="cart"
            title="购物车客服"
            context={{ page: 'cart', cart_count: cart.reduce((n, i) => n + i.qty, 0), member_level: memberLevel }}
            quickReplies={['满减怎么算', '会员有额外折扣吗', '退货怎么退']}
            className="h-[560px]"
          />
        </div>
      </div>
    </div>
  );
}
