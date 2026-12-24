// WEB-062: a deployed build (VERCEL or VERCEL_ENV set) refuses the local live-mode variables read by app/src/lib/live.ts,
// and the notification stream flag read by app/src/updates/LiveUpdates.tsx.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { liveEnvOnDeployError } from '../app/next.config.mjs';

const CONFIG = pathToFileURL(join(dirname(fileURLToPath(import.meta.url)), '../app/next.config.mjs')).href;

test('a deployed build with any live variable is refused', () => {
  for (const key of ['NEXT_PUBLIC_SERVICES_URL', 'NEXT_PUBLIC_DEMO_TOKEN', 'NEXT_PUBLIC_DEMO_STORE', 'NEXT_PUBLIC_LIVE_UPDATES', 'NEXT_PUBLIC_DEMO_ONLINE']) {
    for (const value of ['http://127.0.0.1:8766', '']) {
      assert.match(liveEnvOnDeployError({ VERCEL_ENV: 'preview', [key]: value }), new RegExp(key));
    }
  }
  assert.match(liveEnvOnDeployError({ VERCEL: '1', NEXT_PUBLIC_DEMO_TOKEN: 'x' }), /NEXT_PUBLIC_DEMO_TOKEN/);
});

test('a local build may use live mode, and a deployed build without it passes', () => {
  assert.equal(liveEnvOnDeployError({ NEXT_PUBLIC_SERVICES_URL: 'http://127.0.0.1:8766', NEXT_PUBLIC_DEMO_TOKEN: 'x' }), null);
  assert.equal(liveEnvOnDeployError({ VERCEL_ENV: 'production' }), null);
});

test('loading the config fails the build', () => {
  const load = (env) => spawnSync(process.execPath, ['--input-type=module', '-e', `await import(${JSON.stringify(CONFIG)})`],
    { env: { PATH: process.env.PATH, ...env }, encoding: 'utf8' });
  const refused = load({ VERCEL_ENV: 'preview', NEXT_PUBLIC_DEMO_TOKEN: 'x' });
  assert.notEqual(refused.status, 0);
  assert.match(refused.stderr, /NEXT_PUBLIC_DEMO_TOKEN/);
  assert.equal(load({ VERCEL_ENV: 'preview' }).status, 0);
});
