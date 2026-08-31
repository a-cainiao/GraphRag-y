import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发模式代理 /api → 后端；生产由 nginx 反代
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
