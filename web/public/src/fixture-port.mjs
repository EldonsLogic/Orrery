// Fixture port (WEB-057): an in-memory reference implementation of the public pages port (contract in handler.mjs),
// synthetic data only. It is the known-good port the conformance suite (conformance.mjs) passes on, and the body of the
// synthetic preview adapter (preview.mjs, WEB-059), which is the only way it reaches api/index.mjs. The real port is the
// gateway adapter (WEB-061).

/**
 * Returns a conformance harness: { port, seed, alerts, acceptance, subscribed, checkout }, over a fresh store each call.
 * Every function outside `port` may be sync or return a promise (the suite awaits it). Seeding a ref again replaces its state.
 *   seed.invoice(ref, state)       state: 'open' | 'checkout' (session started, not submitted) | 'pending' (submitted, being confirmed) | 'paid'
 *   seed.contact(ref)              a subscribed contact reachable by an unsubscribe link
 *   seed.document(ref, version, title?)  the current immutable revision for an accept link (a new text is a new version)
 *   seed.revoke(ref)               the ref is refused from now on, whatever its token says
 *   seed.storefront(slug)          a published storefront
 *   alerts()                       what the port logged or alerted (unsubscribe 'unknown' must appear here)
 *   acceptance(ref, nonce)         the stored acceptance record { at, docVersion, locale } or null
 *   subscribed(ref)                true while the contact still receives mail (false after a successful unsubscribe)
 *   checkout(redirectUrl)          the invoice ref the provider session behind a payStart redirect is for, or null
 */
export function createFixtureHarness({ checkoutUrl = (ref) => `https://pay.example.test/checkout/${encodeURIComponent(ref)}` } = {}) {
  const invoices = new Map();
  const contacts = new Map(); // ref -> still subscribed
  const storefronts = new Set();
  const checkouts = new Map(); // redirect URL -> invoice ref
  const documents = new Map();
  const revoked = new Set();
  const used = new Set();
  const acceptances = new Map();
  const alertLog = [];
  // Single use is keyed on (purpose, ref, nonce); the port never sees the token string.
  const key = (kind, ref, nonce) => JSON.stringify([kind, ref, nonce]);
  const live = (ref) => !revoked.has(ref);

  const port = {
    async payStart(ref) { // the nonce does not matter: idempotent until paid
      const state = live(ref) ? invoices.get(ref) : undefined;
      if (state === undefined) return { status: 'unknown' };
      if (state === 'paid') return { status: 'used' };
      if (state === 'pending') return { status: 'pending' };
      invoices.set(ref, 'checkout'); // resumable: a repeat call (Back, double click) gets a session again
      const redirectUrl = checkoutUrl(ref);
      checkouts.set(redirectUrl, ref);
      return { status: 'ok', redirectUrl };
    },
    async unsubscribe(ref, nonce) {
      if (!live(ref) || !contacts.has(ref)) {
        alertLog.push({ event: 'unsubscribe-unknown', ref }); // the page shows "done", so the port must surface this
        return { status: 'unknown' };
      }
      const k = key('unsubscribe', ref, nonce);
      if (used.has(k)) return { status: 'used' };
      used.add(k);
      contacts.set(ref, false);
      return { status: 'ok' };
    },
    async acceptDocument(ref) {
      const d = live(ref) ? documents.get(ref) : undefined;
      return d ? { title: d.title, version: d.version } : null;
    },
    async accept(ref, nonce, { at, docVersion, locale }) {
      const d = live(ref) ? documents.get(ref) : undefined;
      if (!d) return { status: 'unknown' };
      const k = key('accept', ref, nonce);
      if (used.has(k)) return { status: 'used' };
      if (docVersion !== d.version) return { status: 'stale' };
      used.add(k);
      acceptances.set(k, { at, docVersion, locale });
      return { status: 'ok' };
    },
    async storefront(slug) {
      return storefronts.has(slug) ? { slug } : null;
    },
  };

  return {
    port,
    seed: {
      invoice: (ref, state = 'open') => { invoices.set(ref, state); },
      contact: (ref) => { contacts.set(ref, true); },
      document: (ref, version, title = 'Synthetic terms') => { documents.set(ref, { title, version }); },
      revoke: (ref) => { revoked.add(ref); },
      storefront: (slug) => { storefronts.add(slug); },
    },
    alerts: () => alertLog.slice(),
    acceptance: (ref, nonce) => acceptances.get(key('accept', ref, nonce)) ?? null,
    subscribed: (ref) => contacts.get(ref) === true,
    checkout: (redirectUrl) => checkouts.get(redirectUrl) ?? null,
  };
}
