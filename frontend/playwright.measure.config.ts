import { defineConfig, devices } from '@playwright/test'

// The kept measurement of PRF-08 (`make prf08`; e2e/measure/prf08.spec.ts): the frames of the
// chain grid while its cells stream. Not part of the browser suite: it asserts nothing of the
// frames and takes about a quarter of an hour.
//
// The three engines run one after the other, never beside each other, against one backend on the
// fake broker: a second engine would take the processor from the one that is measured. The
// backend is on its own port, away from the suite's 4178 to 4183 and from a backend started by
// hand. S3T_PRF_PORT sets it.
const port = Number(process.env.S3T_PRF_PORT ?? 4184)
const engines = [
  { name: 'chromium', device: devices['Desktop Chrome'] },
  { name: 'firefox', device: devices['Desktop Firefox'] },
  { name: 'webkit', device: devices['Desktop Safari'] },
]

export default defineConfig({
  testDir: 'e2e/measure',
  testMatch: 'prf08.spec.ts',
  timeout: 600_000,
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
    use: { ...engine.device, baseURL: `http://127.0.0.1:${port}` },
  })),
})
