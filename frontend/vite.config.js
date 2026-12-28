import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

const port = process.env.GG_BACKEND_PORT || 8000
// Phones allow the microphone and GPS only over HTTPS. "make phones" creates this certificate.
const phones = process.env.GG_PHONES
  ? { host: true, https: { key: readFileSync('.cert/key.pem'), cert: readFileSync('.cert/cert.pem') } }
  : {}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    ...phones,
    proxy: {
      '/ws': { target: 'ws://127.0.0.1:' + port, ws: true },
      '/api': 'http://127.0.0.1:' + port,
    },
  },
})
