/* ============================================================================
   Home · 商城首页
   商品卡片网格 + 分类筛选 + 搜索；点击进入商品详情（带上下文提问）。
   ========================================================================== */
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Search, ArrowRight, ShoppingCart, Sparkles } from 'lucide-react';
import { Badge, Button, Card, Empty, Input } from '@cogniflow/shared';
import { PRODUCTS, type Product } from '../data/products';
import { useShopStore } from '../store/shop';

const CATEGORIES = ['全部', ...Array.from(new Set(PRODUCTS.map((p) => p.category)))];

export function Home() {
  const [category, setCategory] = useState('全部');
  const [keyword, setKeyword] = useState('');
  const addToCart = useShopStore((s) => s.addToCart);

  const filtered = useMemo(() => {
    return PRODUCTS.filter((p) => {
      const byCat = category === '全部' || p.category === category;
      const kw = keyword.trim().toLowerCase();
      const byKw =
        !kw ||
        p.name.toLowerCase().includes(kw) ||
        p.tagline.toLowerCase().includes(kw) ||
        p.category.includes(keyword.trim());
      return byCat && byKw;
    });
  }, [category, keyword]);

  return (
    <div className="space-y-8">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-cg-lg bg-gradient-to-br from-primary via-primary-deep to-ai p-8 md:p-12 text-white shadow-cg-lg">
        <div className="cg-grid absolute inset-0 opacity-15" />
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
          className="relative max-w-xl"
        >
          <Badge tone="ai" className="mb-4 bg-white/15 text-white">
            <Sparkles className="w-3 h-3" /> Agentic RAG 驱动
          </Badge>
          <h1 className="font-display text-3xl md:text-4xl font-bold leading-tight">
            买东西前先问 AI 客服
          </h1>
          <p className="mt-3 text-white/80 text-sm md:text-base leading-relaxed">
            商品参数、促销券、售后政策、会员升级，一句话问清楚。
            客服会在你浏览、加购、下单的每一步陪着你。
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Button
              variant="default"
              className="bg-white text-primary border-white hover:bg-white/90"
              onClick={() => document.getElementById('products')?.scrollIntoView({ behavior: 'smooth' })}
            >
              逛商品
            </Button>
            <Link to="/chat">
              <Button
                variant="ghost"
                className="text-white border-white/40 hover:bg-white/10"
                icon={<ArrowRight className="w-4 h-4" />}
              >
                打开客服中心
              </Button>
            </Link>
          </div>
        </motion.div>
      </section>

      {/* 搜索 + 分类 */}
      <section id="products" className="space-y-4">
        <div className="flex flex-col md:flex-row md:items-center gap-3">
          <Input
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="搜索商品名称、卖点或分类"
            prefix={<Search className="w-4 h-4" />}
            className="md:max-w-sm"
          />
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            {CATEGORIES.map((c) => (
              <button
                key={c}
                onClick={() => setCategory(c)}
                className={`px-3 h-9 rounded-cg-full text-sm whitespace-nowrap border transition-colors ${
                  category === c
                    ? 'bg-primary text-white border-primary'
                    : 'bg-card text-text-soft border-line hover:border-primary/40'
                }`}
              >
                {c}
              </button>
            ))}
          </div>
        </div>

        {filtered.length === 0 ? (
          <Empty text="没有找到匹配的商品" icon={<Search className="w-7 h-7" />} />
        ) : (
          <motion.div
            layout
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4"
          >
            {filtered.map((p, i) => (
              <ProductCard key={p.id} product={p} index={i} onAdd={() => addToCart(p.id)} />
            ))}
          </motion.div>
        )}
      </section>
    </div>
  );
}

function ProductCard({
  product: p,
  index,
  onAdd,
}: {
  product: Product;
  index: number;
  onAdd: () => void;
}) {
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.04, duration: 0.3 }}
    >
      <Card hoverable bodyClassName="p-0" className="overflow-hidden h-full flex flex-col">
        <Link to={`/product/${p.id}`} className="block flex-1 group">
          <div
            className={`h-40 flex items-center justify-center text-6xl bg-gradient-to-br ${
              p.tone === 'primary'
                ? 'from-primary-weak to-card'
                : p.tone === 'ai'
                  ? 'from-ai-weak to-card'
                  : 'from-accent-weak to-card'
            }`}
          >
            <span className="group-hover:scale-110 transition-transform duration-300">{p.emoji}</span>
          </div>
          <div className="p-4">
            <div className="flex items-center gap-2">
              <Badge tone="neutral">{p.category}</Badge>
              <span className="text-xs text-faint">库存 {p.stock}</span>
            </div>
            <h3 className="mt-2 font-semibold text-text group-hover:text-primary transition-colors">
              {p.name}
            </h3>
            <p className="mt-1 text-xs text-text-muted line-clamp-2">{p.tagline}</p>
          </div>
        </Link>
        <div className="px-4 pb-4 pt-0 flex items-center justify-between">
          <div>
            <span className="text-lg font-bold text-accent">¥{p.price}</span>
            {p.originalPrice && (
              <span className="ml-2 text-xs text-faint line-through">¥{p.originalPrice}</span>
            )}
          </div>
          <Button size="sm" variant="primary" icon={<ShoppingCart className="w-3.5 h-3.5" />} onClick={onAdd}>
            加入购物车
          </Button>
        </div>
      </Card>
    </motion.div>
  );
}
