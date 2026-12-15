import type { Config } from 'tailwindcss';
import sharedPreset from '../shared/tailwind.config';

/**
 * client 沿用 shared 设计系统预设，补充自身内容扫描路径。
 */
export default {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
    '../shared/src/**/*.{js,ts,jsx,tsx}',
  ],
  presets: [sharedPreset as Config],
} satisfies Config;
