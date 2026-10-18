import { fileURLToPath, URL } from 'node:url';

import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';

// https://vitejs.dev/config/
export default defineConfig(() => {
  // 后端地址可用环境变量覆盖（默认 uvicorn app.main:app --port 18117）。
  // 注意：勿用 8000——该端口被本机 DataAgent 后端占用，代理会串台成 401。
  const backend = process.env.VITE_BACKEND ?? 'http://127.0.0.1:18117';
  return {
    plugins: [vue()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      port: 5173,
      host: '127.0.0.1',
      proxy: {
        // 后端 API 代理（/api/v1/** → 后端聚合路由）
        '/api': {
          target: backend,
          changeOrigin: true,
        },
        '/health': {
          target: backend,
          changeOrigin: true,
        },
      },
    },
  };
});
