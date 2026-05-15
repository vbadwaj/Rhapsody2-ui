import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const apiProxy = process.env.VITE_DEV_API_PROXY

export default defineConfig({
  plugins: [vue()],
  optimizeDeps: {
    include: ['molstar/lib/apps/viewer/app.js', 'react', 'react-dom', 'react-dom/client'],
  },
  build: {
    chunkSizeWarningLimit: 6000,
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: apiProxy
    ? {
        proxy: {
          '/api': { target: apiProxy, changeOrigin: true },
        },
      }
    : {},
  preview: apiProxy
    ? {
        host: true,
        proxy: {
          '/api': { target: apiProxy, changeOrigin: true },
        },
      }
    : { host: true },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./tests/setup.js'],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'html'],
      exclude: ['node_modules/', 'tests/', '**/*.config.js', '**/dist/**'],
    },
  },
})
