import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  use: { baseURL: 'http://127.0.0.1:4176/tasks-print/', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npm run dev -- --port 4176',
    url: 'http://127.0.0.1:4176/tasks-print/',
    env: { ACCESS_API_URL: 'http://127.0.0.1:4177', TASKS_PRINT_API_URL: 'http://127.0.0.1:4177' },
  },
})
