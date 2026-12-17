import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const proxyTarget = process.env.VITE_PROXY_TARGET || 'http://localhost:8000'

// In the dev container the project root is /app, so Vite would try to read that
// directory for the SPA route "/app". Serve index.html for it instead (dev only).
const spaAppRoute = {
  name: 'spa-app-route',
  configureServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (req.url === '/app' || req.url === '/app/' || req.url?.startsWith('/app?')) req.url = '/index.html'
      next()
    })
  },
}

export default defineConfig({
  plugins: [spaAppRoute, react()],
  server: {
    host: true,
    port: 3000,
    strictPort: true,
    // Keep the browser's Host header (localhost) so Django's ALLOWED_HOSTS
    // accepts proxied requests; the internal target host (e.g. "lb") is not allowed.
    proxy: {
      '/api': {
        target: proxyTarget,
        changeOrigin: false,
      },
      '/media': {
        target: proxyTarget,
        changeOrigin: false,
      },
    },
  },
})
