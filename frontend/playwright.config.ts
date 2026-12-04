import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';

const origin = 'http://127.0.0.1:8765';
const executablePath = process.env.GEOSURF_E2E_BROWSER_PATH;

export default defineConfig({
  testDir: '../tests/e2e',
  tsconfig: './tsconfig.json',
  use: {
    baseURL: origin,
    browserName: 'chromium',
    launchOptions: { executablePath },
  },
  webServer: {
    command: 'python tests/e2e/serve.py',
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    url: `${origin}/api/v1/health`,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
  },
});
