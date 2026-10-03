import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// В разработке API и медиа отдаёт FastAPI (python run.py --no-browser)
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/media': 'http://127.0.0.1:8000',
    },
  },
  build: {
    chunkSizeWarningLimit: 2500,
  },
})
