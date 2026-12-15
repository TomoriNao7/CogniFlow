/* ============================================================================
    共享环境类型声明
    shared 包不直接依赖 Vite，这里手写 ImportMeta.env 与 CSS 模块声明，
    避免 tsc 报 import.meta.env / *.css 类型缺失。
    ========================================================================== */

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

declare module '*.css';
