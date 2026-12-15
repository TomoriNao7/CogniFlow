/* ============================================================================
   商城演示数据
   与后端知识库中的 iPhone / 耳机等商品口径一致，用于驱动页面与客服上下文。
   ========================================================================== */
export interface Product {
  id: string;
  name: string;
  category: string;
  price: number;
  originalPrice?: number;
  tagline: string;
  description: string;
  specs: { label: string; value: string }[];
  emoji: string;
  tone: 'primary' | 'ai' | 'accent';
  stock: number;
}

export const PRODUCTS: Product[] = [
  {
    id: 'iphone-15-pro',
    name: 'iPhone 15 Pro',
    category: '手机',
    price: 7999,
    originalPrice: 8999,
    tagline: '钛金属设计 · A17 Pro 芯片',
    description: '6.1 英寸超视网膜 XDR 显示屏，钛金属边框，支持 USB-C 与操作按钮。',
    specs: [
      { label: '存储', value: '256GB' },
      { label: '颜色', value: '原色钛金属' },
      { label: '保修', value: '官方 1 年' },
    ],
    emoji: '📱',
    tone: 'primary',
    stock: 12,
  },
  {
    id: 'iphone-15-plus',
    name: 'iPhone 15 Plus',
    category: '手机',
    price: 6999,
    originalPrice: 7499,
    tagline: '大屏长续航 · 128GB 起',
    description: '6.7 英寸大屏，全天候续航，支持灵动岛。',
    specs: [
      { label: '存储', value: '128GB' },
      { label: '颜色', value: '蓝色' },
      { label: '保修', value: '官方 1 年' },
    ],
    emoji: '📱',
    tone: 'accent',
    stock: 20,
  },
  {
    id: 'sony-wh-1000xm5',
    name: '索尼 WH-1000XM5',
    category: '耳机',
    price: 2399,
    originalPrice: 2899,
    tagline: '旗舰降噪头戴式耳机',
    description: '双处理器降噪，30 小时续航，支持快充与多点连接。',
    specs: [
      { label: '续航', value: '30 小时' },
      { label: '快充', value: '3 分钟约 3 小时' },
      { label: '类型', value: '头戴式' },
    ],
    emoji: '🎧',
    tone: 'ai',
    stock: 30,
  },
  {
    id: 'airpods-pro-2',
    name: 'AirPods Pro (第二代)',
    category: '耳机',
    price: 1899,
    tagline: '主动降噪 · 自适应通透模式',
    description: '入耳式降噪耳机，支持主动降噪与无线充电盒。',
    specs: [
      { label: '续航', value: '6 小时（降噪开）' },
      { label: '充电', value: 'USB-C / MagSafe' },
      { label: '类型', value: '入耳式' },
    ],
    emoji: '🎧',
    tone: 'primary',
    stock: 25,
  },
  {
    id: 'member-plus',
    name: '会员 PLUS 权益包',
    category: '会员卡',
    price: 198,
    tagline: '升级 PLUS · 专属折扣与优先客服',
    description: '会员等级升级，享受专属折扣、优先客服与生日礼遇。',
    specs: [
      { label: '有效期', value: '12 个月' },
      { label: '升级条件', value: '消费满额或购买权益包' },
      { label: '权益', value: '折扣 / 优先客服 / 礼遇' },
    ],
    emoji: '💎',
    tone: 'accent',
    stock: 999,
  },
];

export function findProduct(id: string): Product | undefined {
  return PRODUCTS.find((p) => p.id === id);
}
