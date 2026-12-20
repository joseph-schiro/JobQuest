import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev: `npm run dev` proxies the API to the running JobQuest backend.
// Build: outputs into the Python package so the backend serves it. Served from localhost,
// so size barely matters: skip minifying so error reports in jobquest.log name real components.
export default defineConfig({
  plugins: [react()],
  build: { outDir: '../jobquest/static', emptyOutDir: true, minify: false, sourcemap: true },
  server: {
    proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false } },
  },
})
