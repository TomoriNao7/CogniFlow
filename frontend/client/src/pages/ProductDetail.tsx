/* ============================================================================
   ProductDetail · 商品详情页
   左侧商品信息与规格，右侧内嵌客服面板（携带 product_id / page 上下文）。
   ========================================================================== */
import { useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowLeft, ShoppingCart, ShieldCheck, Truck, RotateCcw } from 'lucide-react';
import { Badge, Button, Card, ChatPanel, Empty } from '@cogniflow/shared';
import { findProduct, PRODUCTS } from '../data/products';
import { useShopStore } from '../store/shop';
import { toast } from '@cogniflow/shared';

export function ProductDetail() {
  const { id } = useParams<{ id: string }>();
  const product = useMemo(() => (id ? findProduct(id) : undefined), [id]);
  const addToCart = useShopStore((s) => s.addToCart);

  if (!product) {
    return (
      <div className="py-16">
        <Empty text="商品不存在或已下架" icon={<ShoppingCart className="w-7 h-7" />} />
        <div className="text-center mt-4">
          <Link to="/" className="text-sm text-primary hover:underline">
            返回首页
          </Link>
        </div>
      </div>
    );
  }

  const related = PRODUCTS.filter((p) => p.id !== product.id && p.category === product.category).slice(0, 3);

  return (
    <div className="space-y-6">
      <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-text-muted hover:text-text">
        <ArrowLeft className="w-4 h-4" /> 返回商品列表
      </Link>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-5 items-start">
        {/* 左：商品信息 */}
        <motion.div
          initial={{ opacity: 0, x: -12 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.3 }}
          className="lg:col-span-3 space-y-4"
        >
          <Card bodyClassName="p-0" className="overflow-hidden">
            <div
              className={`h-64 flex items-center justify-center text-8xl bg-gradient-to-br ${
                product.tone === 'primary'
                  ? 'from-primary-weak to-card'
                  : product.tone === 'ai'
                    ? 'from-ai-weak to-card'
                    : 'from-accent-weak to-card'
              }`}
            >
              <motion.span
                initial={{ scale: 0.8 }}
                animate={{ scale: 1 }}
                transition={{ type: 'spring', stiffness: 180 }}
              >
                {product.emoji}
              </motion.span>
            </div>
            <div className="p-5 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="primary">{product.category}</Badge>
                    <span className="text-xs text-faint">库存 {product.stock}</span>
                  </div>
                  <h1 className="mt-2 font-display text-2xl font-bold text-text">{product.name}</h1>
                  <p className="mt-1 text-sm text-text-muted">{product.description}</p>
                </div>
                <div className="text-right shrink-0">
                  <div className="text-2xl font-bold text-accent">¥{product.price}</div>
                  {product.originalPrice && (
                    <div className="text-xs text-faint line-through">¥{product.originalPrice}</div>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                {product.specs.map((s) => (
                  <div key={s.label} className="rounded-cg-sm bg-bg border border-line-soft px-3 py-2">
                    <div className="text-[11px] text-faint">{s.label}</div>
                    <div className="text-sm font-medium text-text">{s.value}</div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap gap-2">
                <Button variant="primary" icon={<ShoppingCart className="w-4 h-4" />} onClick={() => { addToCart(product.id); toast.success(`已加入购物车：${product.name}`); }}>
                  加入购物车
                </Button>
                <Link to="/cart">
                  <Button variant="default">去结算</Button>
                </Link>
              </div>
            </div>
          </Card>

          <Card title="购物保障">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {[
                { icon: ShieldCheck, title: '正品保障', desc: '支持官方验货' },
                { icon: Truck, title: '极速发货', desc: '当日 16 点前下单' },
                { icon: RotateCcw, title: '7 天无理由', desc: '部分商品除外' },
              ].map(({ icon: Icon, title, desc }) => (
                <div key={title} className="flex items-start gap-2.5">
                  <span className="w-9 h-9 rounded-cg-sm bg-primary-weak text-primary flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </span>
                  <div>
                    <div className="text-sm font-medium text-text">{title}</div>
                    <div className="text-xs text-faint">{desc}</div>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {related.length > 0 && (
            <Card title="同分类推荐">
              <div className="grid grid-cols-3 gap-3">
                {related.map((p) => (
                  <Link
                    key={p.id}
                    to={`/product/${p.id}`}
                    className="rounded-cg-sm border border-line-soft p-3 hover:border-primary/40 transition-colors"
                  >
                    <div className="text-3xl text-center">{p.emoji}</div>
                    <div className="mt-2 text-sm font-medium text-text truncate">{p.name}</div>
                    <div className="text-xs text-accent font-semibold">¥{p.price}</div>
                  </Link>
                ))}
              </div>
            </Card>
          )}
        </motion.div>

        {/* 右：内嵌客服 */}
        <motion.div
          initial={{ opacity: 0, x: 12 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.3, delay: 0.08 }}
          className="lg:col-span-2 lg:sticky lg:top-24"
        >
          <ChatPanel
            sessionKey={`product-${product.id}`}
            title={`咨询：${product.name}`}
            context={{ page: 'product_detail', product_id: product.id, product_name: product.name }}
            quickReplies={[
              `${product.name} 有什么缺点？`,
              '保修政策是怎样的？',
              '现在有什么优惠',
            ]}
            className="h-[640px]"
          />
        </motion.div>
      </div>
    </div>
  );
}
