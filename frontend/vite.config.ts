import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const agentTarget = process.env.VITE_AGENT_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: agentTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})