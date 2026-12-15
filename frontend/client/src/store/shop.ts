/* ============================================================================
   商城本地状态（zustand）
   购物车与订单为前端演示状态，持久化到 localStorage；不依赖后端接口。
   ========================================================================== */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { PRODUCTS, type Product } from '../data/products';

export interface CartItem {
  productId: string;
  qty: number;
}

export interface OrderItem {
  productId: string;
  name: string;
  price: number;
  qty: number;
}

export interface Order {
  id: string;
  items: OrderItem[];
  total: number;
  status: '待发货' | '已发货' | '已完成';
  createdAt: string;
  memberLevel: string;
}

interface ShopState {
  memberLevel: string;
  cart: CartItem[];
  orders: Order[];
  setMemberLevel: (level: string) => void;
  addToCart: (productId: string, qty?: number) => void;
  setQty: (productId: string, qty: number) => void;
  removeFromCart: (productId: string) => void;
  clearCart: () => void;
  checkout: () => Order | null;
  cartCount: () => number;
  cartTotal: () => number;
}

export const useShopStore = create<ShopState>()(
  persist(
    (set, get) => ({
      memberLevel: '普通会员',
      cart: [],
      orders: [],
      setMemberLevel: (level) => set({ memberLevel: level }),
      addToCart: (productId, qty = 1) =>
        set((s) => {
          const found = s.cart.find((i) => i.productId === productId);
          if (found) {
            return {
              cart: s.cart.map((i) =>
                i.productId === productId ? { ...i, qty: i.qty + qty } : i,
              ),
            };
          }
          return { cart: [...s.cart, { productId, qty }] };
        }),
      setQty: (productId, qty) =>
        set((s) => ({
          cart:
            qty <= 0
              ? s.cart.filter((i) => i.productId !== productId)
              : s.cart.map((i) => (i.productId === productId ? { ...i, qty } : i)),
        })),
      removeFromCart: (productId) =>
        set((s) => ({ cart: s.cart.filter((i) => i.productId !== productId) })),
      clearCart: () => set({ cart: [] }),
      checkout: () => {
        const { cart, orders, memberLevel } = get();
        if (cart.length === 0) return null;
        const items: OrderItem[] = cart.map((i) => {
          const p = PRODUCTS.find((x) => x.id === i.productId)!;
          return { productId: p.id, name: p.name, price: p.price, qty: i.qty };
        });
        const total = items.reduce((acc, i) => acc + i.price * i.qty, 0);
        const order: Order = {
          id: `CF${Date.now().toString().slice(-8)}`,
          items,
          total,
          status: '待发货',
          createdAt: new Date().toLocaleString('zh-CN', { hour12: false }),
          memberLevel,
        };
        set({ orders: [order, ...orders], cart: [] });
        return order;
      },
      cartCount: () => get().cart.reduce((n, i) => n + i.qty, 0),
      cartTotal: () =>
        get().cart.reduce((sum, i) => {
          const p = PRODUCTS.find((x) => x.id === i.productId);
          return sum + (p ? p.price * i.qty : 0);
        }, 0),
    }),
    { name: 'cogniflow-shop' },
  ),
);

export function cartProduct(item: CartItem): Product | undefined {
  return PRODUCTS.find((p) => p.id === item.productId);
}
