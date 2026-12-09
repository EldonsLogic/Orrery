// Synthetic preview adapter (WEB-059): an in-memory port so a preview deploy can complete pay, unsubscribe and accept links
// before the gateway adapter (WEB-061) exists. Synthetic data only; it can never serve production:
// previewPortFromEnv() hands it out only when VERCEL_ENV is exactly `preview`, VERCEL_TARGET_ENV (if set) is too, and
// PUBLIC_PREVIEW_ADAPTER is exactly `synthetic`; the handler also drops it when it runs as production.
// It refuses (throws, so the page answers 503) any ref outside the `synthetic_` namespace, so even a validly signed link for
// something else is never paid, accepted or shown as unsubscribed. State is per instance and lost on a cold start.
import { createFixtureHarness } from './fixture-port.mjs';

const NAMESPACE = 'synthetic_';
export const SYNTHETIC_REFS = Object.freeze({ pay: 'synthetic_pay_0001', unsubscribe: 'synthetic_unsub_0001', accept: 'synthetic_accept_0001' });

function syntheticOnly(ref) {
  if (typeof ref !== 'string' || !ref.startsWith(NAMESPACE)) throw new Error('preview adapter: synthetic refs only');
}

/** The fixture harness behind the guard. `payHosts` is PUBLIC_PAY_HOSTS: the pay redirect goes to the first one (none: 503). */
export function createPreviewHarness(payHosts = []) {
  const harness = createFixtureHarness({ checkoutUrl: () => (payHosts[0] ? `https://${payHosts[0]}/synthetic-checkout` : '') });
  const guarded = Object.fromEntries(['payStart', 'unsubscribe', 'acceptDocument', 'accept'].map((name) => [name, async (ref, ...rest) => {
    syntheticOnly(ref);
    return harness.port[name](ref, ...rest);
  }]));
  return { ...harness, port: { ...guarded, storefront: harness.port.storefront, synthetic: true } };
}

/** The port for api/index.mjs: null (every route answers 503) unless this is a preview deploy that asked for the adapter. */
export function previewPortFromEnv(env, payHosts, logger = console) {
  const asked = env.PUBLIC_PREVIEW_ADAPTER;
  if (asked === undefined) return null;
  const target = env.VERCEL_TARGET_ENV; // a custom environment carries its own name here
  if (asked !== 'synthetic' || env.VERCEL_ENV !== 'preview' || (target !== undefined && target !== 'preview')) {
    try { logger.error('public_pages_preview_adapter_refused'); } catch { /* logging never stops the cold start */ }
    return null;
  }
  const { port, seed } = createPreviewHarness(payHosts);
  seed.invoice(SYNTHETIC_REFS.pay, 'open');
  seed.contact(SYNTHETIC_REFS.unsubscribe);
  seed.document(SYNTHETIC_REFS.accept, 'synthetic-rev-1');
  return port;
}
