import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const sessionCookie = /(?:^|;\s*)olympiad_session=([\w-]+)(?=;|$)/

function forwardSession(server) {
  server.on('proxyReq', (outgoing, incoming) => {
    const token = sessionCookie.exec(incoming.headers.cookie ?? '')?.[1]
    outgoing.removeHeader('cookie')
    outgoing.removeHeader('authorization')
    if (token && incoming.headers['x-olympiad-cabinet'] === '1') {
      outgoing.setHeader('authorization', 'Bearer ' + token)
    }
  })
}

const proxy = {
  '/tasks-print/api/auth/': {
    target: process.env.ACCESS_API_URL ?? 'http://127.0.0.1:8001',
    rewrite: (path) => path.replace(/^\/tasks-print\/api/, ''),
  },
  '/tasks-print/api/intake/': {
    target: process.env.SUBMISSIONS_API_URL ?? 'http://127.0.0.1:8003',
    rewrite: (path) => path.replace(/^\/tasks-print\/api\/intake/, ''),
    configure: forwardSession,
  },
  '/tasks-print/api/': {
    target: process.env.TASKS_PRINT_API_URL ?? 'http://127.0.0.1:8002',
    rewrite: (path) => path.replace(/^\/tasks-print\/api/, ''),
    configure: forwardSession,
  },
}

export default defineConfig({
  base: '/tasks-print/',
  plugins: [react()],
  server: { host: '127.0.0.1', strictPort: true, proxy },
  preview: { host: '127.0.0.1', strictPort: true, proxy },
})
