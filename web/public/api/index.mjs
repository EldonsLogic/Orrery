// Vercel function entry. Keys come from the environment; the backend port is wired by the gateway adapter
// (a later row). Until both exist every route fails closed with 503, which is the safe default.
import { createHandler } from '../src/handler.mjs';

function keysFromEnv(env) {
  // PUBLIC_LINK_KEYS: JSON with one key set per purpose (WEB-056), each {"active":"<kid>","secrets":{"<kid>":"<32+ random bytes, base64url>"}}:
  // {"pay":{...},"accept":{...},"unsubscribe":{...}}. Never committed (ADR-0018); see docs/runbooks/public-link-keys.md.
  try { return JSON.parse(env.PUBLIC_LINK_KEYS ?? ''); } catch { return null; }
}

const handler = createHandler({ keys: keysFromEnv(process.env), port: null, production: process.env.VERCEL_ENV === 'production', payHosts: (process.env.PUBLIC_PAY_HOSTS ?? '').split(',').map((h) => h.trim()).filter(Boolean) });

export default { fetch: (request) => handler(request) };
