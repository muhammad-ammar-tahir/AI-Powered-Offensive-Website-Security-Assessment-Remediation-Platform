import path from 'path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          // Claim common dependencies before grouping the lazy workspace.
          groups: [
            { name: 'bootstrap', tags: ['$initial'] },
            {
              name: 'forms',
              test: /src\/(lib\/zod-schemas|components\/(layout\/Brand|ui\/(input|label|checkbox)))\./,
            },
            { name: 'workspace', test: /src\/components\/layout\/AppShell\./ },
            { name: 'shared-ui', test: /src\/components\/(shared|ui)\//, minShareCount: 4 },
          ],
        },
      },
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
})
