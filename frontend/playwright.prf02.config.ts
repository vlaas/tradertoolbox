import { defineConfig, devices } from '@playwright/test'

// The kept measurement of PRF-02 (`make prf02`; e2e/measure/prf02.spec.ts): from a changed control
// to the redrawn payoff panel. Not part of the browser suite: it asserts nothing of the times and
// takes about a quarter of an hour.
//
// The three engines run one after the other, never beside each other, against one backend on the
// fake broker: a second engine would take the processor from the one that is measured. The
// backend is on its own port, away from the suite's 4178 to 4183, PRF-08's 4184, a look's 4186,
// the not-live measurement's 4188 and port 4190, which Firefox refuses. S3T_PRF02_PORT sets it.
const port = Number(process.env.S3T_PRF02_PORT ?? 4192)
const engines = [
  { name: 'chromium', device: devices['Desktop Chrome'] },
  { name: 'firefox', device: devices['Desktop Firefox'] },
  { name: 'webkit', device: devices['Desktop Safari'] },
]

export default defineConfig({
  testDir: 'e2e/measure',
  testMatch: 'prf02.spec.ts',
  timeout: 900_000,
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
  projects: engines.map((engine) => ({
    name: engine.name,
    use: {
      ...engine.device,
      viewport: { width: 1440, height: 900 },
      baseURL: `http://127.0.0.1:${port}`,
    },
  })),
})
