import { defineConfig, devices } from '@playwright/test'

// The kept measurement of how long a market-implied number of a ticket is not live after the
// stream comes back (`make notlive`; e2e/measure/notlive.spec.ts; WP-1.6). Not part of the
// browser suite: it asserts nothing of the times, and takes some minutes.
//
// What it times is the backend's (the surface's next fit), so one engine is enough: Chromium. Its
// backend is on its own port, away from the suite's 4178 to 4183, PRF-08's 4184 and a look's 4186
// (Firefox refuses 4190). S3T_NOTLIVE_PORT sets it.
const port = Number(process.env.S3T_NOTLIVE_PORT ?? 4188)

export default defineConfig({
  testDir: 'e2e/measure',
  testMatch: 'notlive.spec.ts',
  timeout: 1_800_000,
  expect: { timeout: 20_000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  webServer: {
    command: `uv run python tools/e2e_backend.py --port ${port} --control-port ${port + 1} --frontend ../frontend/dist`,
    cwd: '../backend',
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: false,
    gracefulShutdown: { signal: 'SIGTERM' as const, timeout: 10_000 },
    timeout: 60_000,
    stdout: 'ignore',
    stderr: 'ignore',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${port}` },
    },
  ],
})
