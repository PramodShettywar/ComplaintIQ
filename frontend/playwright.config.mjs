import { defineConfig } from '@playwright/test'

export default defineConfig({ testMatch: 'e2e.spec.mjs', workers: 2, timeout: 30000, reporter: 'list', use: { baseURL: process.env.BASE_URL ?? 'http://localhost:8000', trace: 'off' } })
