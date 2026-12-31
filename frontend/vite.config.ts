import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: "127.0.0.1",
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/docs": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/openapi.json": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/llms.txt": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    // 路由级懒加载 + 手动分包后，同步首屏 chunk 已很小；955KB 的 markdown 分包为按需加载
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          // Markdown 渲染链路（语法高亮、数学公式、解析器）独立分包，仅详情 / 抽屉 / AI 页按需加载
          if (/react-syntax-highlighter|refractor|prismjs|katex|rehype-katex|remark-math|remark-gfm|remark-breaks|remark-emoji|react-markdown|mdast|micromark|unified|unist|hast/.test(id)) {
            return "markdown";
          }
          if (/node_modules[\\/](react|react-dom|scheduler|react-router|react-router-dom|zustand|use-sync-external-store)[\\/]/.test(id)) {
            return "react-vendor";
          }
          if (/node_modules[\\/](@radix-ui|@floating-ui|lucide-react|clsx|zod)[\\/]/.test(id)) {
            return "ui-vendor";
          }
          return undefined;
        },
      },
    },
  },
});
