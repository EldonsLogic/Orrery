// Static export: the app renders in the browser; no server code touches tenant data (ADR-0022).
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// WEB-062: live mode (app/src/lib/live.ts) and the notification stream (OPR-027) are for a local build only. Its variables are inlined into the bundle, so a
// deployed build (Vercel sets VERCEL and VERCEL_ENV) with any of them present fails here instead of shipping them.
const LIVE_VARS = ['NEXT_PUBLIC_SERVICES_URL', 'NEXT_PUBLIC_DEMO_TOKEN', 'NEXT_PUBLIC_DEMO_STORE', 'NEXT_PUBLIC_LIVE_UPDATES', 'NEXT_PUBLIC_DEMO_ONLINE'];

export function liveEnvOnDeployError(env) {
  if (!env.VERCEL_ENV && !env.VERCEL) return null;
  const set = LIVE_VARS.filter((key) => env[key] !== undefined);
  return set.length ? `Remove ${set.join(' and ')} from this deployment: live mode is for local builds only (WEB-062).` : null;
}

const liveEnvError = liveEnvOnDeployError(process.env);
if (liveEnvError) throw new Error(liveEnvError);

/** @type {import('next').NextConfig} */
export default {
  // The login checks tenant colours against the platform surface in docs/brand/tokens (read-only import), so the bundler root is the repo root.
  turbopack: { root: resolve(dirname(fileURLToPath(import.meta.url)), '../..') },
  output: 'export',
  trailingSlash: true,
  reactStrictMode: true,
  agentRules: false, // do not generate an AGENTS.md; the repo root AGENTS.md is the only one
};
