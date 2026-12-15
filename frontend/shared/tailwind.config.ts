import type { Config } from 'tailwindcss';

/**
 * CogniFlow 设计系统 Tailwind 预设。
 * 颜色统一映射到 tokens.css 的 CSS 变量，避免组件里写死色值。
 * admin / client 在各自的 tailwind.config 中 extends 本预设。
 */
export default {
  theme: {
    extend: {
      colors: {
        // 主色 · 靛蓝
        primary: {
          DEFAULT: 'var(--cg-primary)',
          weak: 'var(--cg-primary-weak)',
          deep: 'var(--cg-primary-deep)',
          soft: 'var(--cg-primary-soft)',
        },
        // 辅色 · 青绿
        ai: {
          DEFAULT: 'var(--cg-ai)',
          weak: 'var(--cg-ai-weak)',
          deep: 'var(--cg-ai-deep)',
        },
        // 强调 · 珊瑚
        accent: {
          DEFAULT: 'var(--cg-accent)',
          weak: 'var(--cg-accent-weak)',
          deep: 'var(--cg-accent-deep)',
        },
        // 语义色
        ok: {
          DEFAULT: 'var(--cg-ok)',
          weak: 'var(--cg-ok-weak)',
        },
        warn: {
          DEFAULT: 'var(--cg-warn)',
          weak: 'var(--cg-warn-weak)',
        },
        danger: {
          DEFAULT: 'var(--cg-danger)',
          weak: 'var(--cg-danger-weak)',
        },
        info: {
          DEFAULT: 'var(--cg-info)',
          weak: 'var(--cg-info-weak)',
        },
        // 中性色
        text: {
          DEFAULT: 'var(--cg-text)',
          soft: 'var(--cg-text-2)',
          muted: 'var(--cg-muted)',
          faint: 'var(--cg-faint)',
        },
        line: {
          DEFAULT: 'var(--cg-line)',
          soft: 'var(--cg-line-2)',
        },
        bg: 'var(--cg-bg)',
        card: 'var(--cg-card)',
      },
      fontFamily: {
        sans: ['var(--cg-font-sans)'],
        mono: ['var(--cg-font-mono)'],
      },
      borderRadius: {
        cg: 'var(--cg-radius)',
        'cg-sm': 'var(--cg-radius-sm)',
        'cg-xs': 'var(--cg-radius-xs)',
      },
      boxShadow: {
        cg: 'var(--cg-shadow)',
        'cg-lg': 'var(--cg-shadow-lg)',
      },
      keyframes: {
        'cg-shimmer': {
          '0%': { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
        'cg-pulse': {
          '0%, 100%': { opacity: '1', transform: 'scale(1)' },
          '50%': { opacity: '0.55', transform: 'scale(1.12)' },
        },
        'cg-fade-in': {
          from: { opacity: '0' },
          to: { opacity: '1' },
        },
        'cg-slide-up': {
          from: { opacity: '0', transform: 'translateY(12px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'cg-slide-in-right': {
          from: { opacity: '0', transform: 'translateX(24px)' },
          to: { opacity: '1', transform: 'translateX(0)' },
        },
      },
      animation: {
        'cg-shimmer': 'cg-shimmer 1.5s infinite',
        'cg-pulse': 'cg-pulse 1.8s ease-in-out infinite',
        'cg-fade-in': 'cg-fade-in 0.3s ease-out',
        'cg-slide-up': 'cg-slide-up 0.3s ease-out',
        'cg-slide-in-right': 'cg-slide-in-right 0.3s ease-out',
      },
    },
  },
} satisfies Config;
