import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const port = process.env.GG_BACKEND_PORT || 8000

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/ws': { target: 'ws://127.0.0.1:' + port, ws: true },
      '/api': 'http://127.0.0.1:' + port,
    },
  },
})
