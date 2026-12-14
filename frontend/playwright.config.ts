import { defineConfig } from '@playwright/test'
import path from 'node:path'

const python = path.resolve('..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const backend = 'http://127.0.0.1:18123'
const baseURL = 'http://127.0.0.1:15173'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 30000,
  use: { baseURL, screenshot: 'only-on-failure' },
  webServer: [
    {
      command: `"${python}" ../backend/tests/mock_server.py`,
      url: backend + '/api/health',
      timeout: 45000,
      env: { PYTHONUTF8: '1' },
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 15173 --strictPort',
      url: baseURL,
      env: { AME_BACKEND: backend },
    },
  ],
})
