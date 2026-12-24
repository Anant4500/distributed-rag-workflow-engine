import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

import { APP_NAME } from './src/brand.ts'

// In development the browser only talks to the Vite server, which forwards API calls to FastAPI.
// Same-origin requests mean no CORS issues in development, and no API URL baked into the bundle.
// Inside Docker Compose the target is the `api` container instead of 127.0.0.1.
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'

// What browsers must not do with our pages. The API has its own list in
// backend/app/core/security_headers.py.
const headers = {
  // Never inside a page of somebody else, who could put invisible buttons over it.
  'X-Frame-Options': 'DENY',
  // Do not guess that a file could be a script.
  'X-Content-Type-Options': 'nosniff',
  // The address of a page contains IDs. Other websites do not need to know them.
  'Referrer-Policy': 'no-referrer',
}

// Scripts, styles and data only from our own address. So even if somebody managed to put a script into
// a page, it could neither run nor send anything away. Not for the development server, which needs scripts
// inside the page. Whatever serves `dist` online must send all of these headers.
const contentSecurityPolicy = [
  "default-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ')

const proxy = {
  '/api': apiTarget,
  '/health': apiTarget,
  '/ready': apiTarget,
}

const appName: Plugin = {
  name: 'app-name',
  transformIndexHtml: (html) => html.replaceAll('%APP_NAME%', APP_NAME),
}

export default defineConfig({
  plugins: [react(), tailwindcss(), appName],
  // Never put small files into the CSS as `data:` addresses, which our security rules refuse.
  build: { assetsInlineLimit: 0 },
  server: {
    port: 5173,
    strictPort: true,
    headers,
    proxy,
    // File-change events don't cross from Windows into Docker bind mounts, so poll there instead.
    watch: { usePolling: process.env.VITE_USE_POLLING === 'true' },
  },
  // `npm run build`, then `npm run preview`: the website as it will be online.
  preview: {
    port: 4173,
    strictPort: true,
    headers: { ...headers, 'Content-Security-Policy': contentSecurityPolicy },
    proxy,
  },
})
