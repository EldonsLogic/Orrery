// Vercel function entry. Keys come from the environment; the real backend port is the gateway adapter (WEB-061). Until it
// exists every route fails closed with 503, except on a preview deploy that opts into the synthetic adapter (preview.mjs).
import { createHandler } from '../src/handler.mjs';
import { previewPortFromEnv } from '../src/preview.mjs';
import { storeFromEnv } from '../src/sharedstore.mjs';

function keysFromEnv(env) {
  // PUBLIC_LINK_KEYS: JSON with one key set per purpose (WEB-056), each {"active":"<kid>","secrets":{"<kid>":"<32+ random bytes, base64url>"}}:
  // {"pay":{...},"accept":{...},"unsubscribe":{...}}. Never committed (ADR-0018); see docs/runbooks/public-link-keys.md.
  try { return JSON.parse(env.PUBLIC_LINK_KEYS ?? ''); } catch { return null; }
}

// Shared rate-limit store (WEB-055) when PUBLIC_RATE_LIMIT_STORE_* are set; otherwise per-instance memory. Go-live needs a WAF rule,
// with or without the store (docs/runbooks/public-rate-limit.md).
const keys = keysFromEnv(process.env);
const payHosts = (process.env.PUBLIC_PAY_HOSTS ?? '').split(',').map((h) => h.trim()).filter(Boolean);
const handler = createHandler({
  keys,
  store: storeFromEnv(process.env, console, keys) ?? undefined,
  port: previewPortFromEnv(process.env, payHosts),
  production: process.env.VERCEL_ENV === 'production',
  payHosts,
});

export default { fetch: (request) => handler(request) };
