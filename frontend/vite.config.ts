import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development the browser only talks to the Vite server, which forwards API calls to FastAPI.
// Same-origin requests mean no CORS issues in development, and no API URL baked into the bundle.
// Inside Docker Compose the target is the `api` container instead of 127.0.0.1.
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': apiTarget,
      '/health': apiTarget,
      '/ready': apiTarget,
    },
    // File-change events don't cross from Windows into Docker bind mounts, so poll there instead.
    watch: { usePolling: process.env.VITE_USE_POLLING === 'true' },
  },
})
