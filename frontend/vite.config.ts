import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vitest/config'

// `npm run build` writes dist/ with relative asset paths; the backend serves it (SEC-07).
//
// `S3T_BACKEND=http://<listen address>:<port> npm run dev` serves the app from Vite and sends /api,
// the WebSocket with it, to that backend. The dev server is another origin, which the backend
// refuses (SEC-02), so the proxy states the backend's own origin. No address is written here.
const backend = process.env.S3T_BACKEND
const origin = backend ? new URL(backend).origin : undefined

export default defineConfig({
  plugins: [svelte()],
  base: './',
  build: { outDir: 'dist', emptyOutDir: true },
  server: origin
    ? {
        proxy: {
          '/api': {
            target: origin,
            ws: true,
            changeOrigin: true,
            configure: (proxy) => {
              proxy.on('proxyReq', (request) => request.setHeader('origin', origin))
              proxy.on('proxyReqWs', (request) => request.setHeader('origin', origin))
            },
          },
        },
      }
    : undefined,
  // Two projects: the modules without runes as vitest runs them in node, compiled for the server;
  // and the stores in runes (`*.svelte.test.ts`), compiled as the browser gets them, so that their
  // effects run (`src/stores/runes.environment.ts`).
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: 'node',
          include: ['src/**/*.test.ts', 'tools/**/*.test.ts'],
          exclude: ['src/**/*.svelte.test.ts'],
          environment: 'node',
        },
      },
      {
        extends: true,
        resolve: { conditions: ['browser'] },
        test: {
          name: 'runes',
          include: ['src/**/*.svelte.test.ts'],
          environment: './src/stores/runes.environment.ts',
          // One svelte, the browser's: left to node, `svelte` is the server's beside it.
          server: { deps: { inline: ['svelte'] } },
        },
      },
    ],
  },
})
