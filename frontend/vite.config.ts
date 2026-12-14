import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

// Only the local port is read here. Model credentials stay on the backend.
const port = loadEnv('development', '..', 'APP_PORT').APP_PORT || '8000'
export default defineConfig({
  plugins: [vue()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/node_modules/vis-network/')) return 'graph-network'
          if (/\/node_modules\/(vis-data|vis-util|@egjs|keycharm)\//.test(id)) return 'graph-data'
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.AME_BACKEND || `http://127.0.0.1:${port}`,
        changeOrigin: false,
      },
    },
  },
})
