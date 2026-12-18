import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const { SAM_API_ORIGIN = 'http://127.0.0.1:3000' } = loadEnv(mode, process.cwd(), 'SAM_')
  return {
    plugins: [react(), tailwindcss()],
    build: { rollupOptions: { output: { manualChunks: {
      charts: ['recharts'],
    } } } },
    server: {
      host: '127.0.0.1',
      strictPort: true,
      proxy: {
        '/api': { target: SAM_API_ORIGIN, rewrite: path => path.replace(/^\/api/, '') },
      },
    },
  }
})
