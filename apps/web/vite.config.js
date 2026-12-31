import { readFileSync } from 'node:fs';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

/** Answer unknown addresses the way the finished app does, not with the app itself. */
const notFoundPage = {
  name: 'not-found-page',
  configureServer: (server) => () => {
    server.middlewares.use((_request, response) => {
      response.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8' });
      response.end(readFileSync('public/404.html'));
    });
  },
};

const core = process.env.KAIRO_CORE_URL ?? 'http://127.0.0.1:8000';

export default defineConfig({
  appType: 'mpa',
  plugins: [svelte(), notFoundPage],
  // Lets tests use the browser version of Svelte's reactivity.
  resolve: process.env.VITEST ? { conditions: ['browser'] } : {},
  build: { sourcemap: false },
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': core,
      '/auth': core,
      '/ws': { target: core, ws: true },
    },
  },
});
