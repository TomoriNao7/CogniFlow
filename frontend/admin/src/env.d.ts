/* ============================================================================
    admin 环境类型声明
    admin 直接编译 @cogniflow/shared 的源码（workspace 源码引用），shared 侧
    的 ambient 声明不会自动进入 admin 的编译程序，故此处补齐：
    1) import.meta.env；2) *.css 模块声明。
    ========================================================================== */

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

declare module '*.css';
