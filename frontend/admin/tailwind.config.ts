import type { Config } from 'tailwindcss';
import sharedPreset from '../shared/tailwind.config';

/**
 * admin 后台沿用 shared 设计系统预设，仅补充内容扫描路径。
 */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  presets: [sharedPreset as Config],
} satisfies Config;
