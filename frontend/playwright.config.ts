import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: /.*\.e2e\.ts/,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      command:
        'rm -f /tmp/mandiflow_e2e.db && DATABASE_URL=sqlite:////tmp/mandiflow_e2e.db .venv/bin/alembic upgrade head && DATABASE_URL=sqlite:////tmp/mandiflow_e2e.db APP_ENV=development ALLOW_DEMO_SEED=true .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000',
      cwd: '../backend',
      port: 8000,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: 'npm run dev -- --port 4173 --host 127.0.0.1',
      cwd: '.',
      port: 4173,
      reuseExistingServer: false,
      timeout: 30_000,
    },
  ],
});
