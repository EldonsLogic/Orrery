import { defineConfig } from 'vitest/config';

// Marketing unit tests (messages parity, page map, SEO plumbing). Run with `pnpm -C web/marketing test`.
export default defineConfig({
  test: { include: ['src/**/*.test.ts'], environment: 'node' },
});
