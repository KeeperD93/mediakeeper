import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// They replace ``window.location`` or change the time zone: a vm context allows neither.
const OWN_PROCESS = [
  'src/__tests__/apiClient.portalClosed.test.js',
  'src/__tests__/apiClient.sessionRenewal.test.js',
  'src/__tests__/LoginView.navigation.test.js',
  'src/__tests__/MaintenanceStreakPauses.test.js',
  'src/__tests__/restoredPage.test.js',
  'src/__tests__/signInPage.test.js',
  'src/__tests__/useAdultReport.refused.test.js',
  'src/__tests__/useFeedbackForm.sessionEnded.test.js',
  'src/utils/__tests__/calendarDay.test.js',
]

export default defineConfig({
  plugins: [vue({ template: { transformAssetUrls: { includeAbsolute: false } } })],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    environmentOptions: {
      jsdom: { url: 'http://localhost/' },
    },
    globals: true,
    setupFiles: ['./src/__tests__/setup.js'],
    exclude: ['**/node_modules/**', '**/dist/**'],
    // Each file still gets its own page. In a vm context building one is nearly
    // free, where a worker per file spends nine tenths of the run on it.
    projects: [
      {
        extends: true,
        test: {
          name: 'unit',
          pool: 'vmThreads',
          include: ['src/**/*.{test,spec}.{js,mjs,ts}'],
          exclude: OWN_PROCESS,
        },
      },
      {
        extends: true,
        test: { name: 'own process', include: OWN_PROCESS },
      },
    ],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'html'],
      include: ['src/**/*.{js,vue}'],
      exclude: [
        'src/**/*.{test,spec}.{js,mjs}',
        'src/**/__tests__/**',
        'src/main.js',
        'src/router/**',
        'src/locales/**',
      ],
      // Progressive floor. Baseline 2026-05-06: statements 3.51% / branches
      // 2.49% / functions 2.41% / lines 3.66%. Threshold 2 prevents obvious
      // regressions and should be raised as smoke tests grow.
      thresholds: {
        statements: 2,
        branches: 2,
        functions: 2,
        lines: 2,
      },
    },
  },
})
