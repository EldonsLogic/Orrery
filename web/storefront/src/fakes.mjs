// In-memory stand-ins for the ports, for tests and local work only. Synthetic data: each port says so
// (`synthetic`), and the HTTP surface refuses every request when it finds one outside local mode.
// `faults` is a queue consumed by the two stock writes: 'lost_before' | 'lost_after' | 'unknown'.
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';

const SHIPPING = JSON.parse(readFileSync(new URL('../fixtures/shipping.json', import.meta.url), 'utf8'));

export function createFakes({ stores, stockOnHand = 10, now = Date.now, capabilities = SHIPPING } = {}) {
  const records = new Map(); // tenantId/idempotencyKey -> result
  const held = new Map(); // tenantId/itemRef -> quantity
  const reservations = new Map(); // tenantId/reservationId -> what it holds
  const calls = { stock: [], figures: [], payments: [], shipping: [] };
  const faults = [];
  const done = (result) => ({ ok: true, result, auditId: 'aud_fake00000001', replayed: false });

  const refused = (code) => ({ ok: false, error: { code, retryable: false, messageKey: `bo.error.${code}` }, auditId: 'aud_fake00000002' });

  const stock = {
    synthetic: true,
    async call(request) {
      calls.stock.push(request);
      const { context: { tenantId }, operation, input } = request;
      const key = `${tenantId}/${input.idempotencyKey}`;
      if (operation === 'get_outcome') {
        return done(records.get(key) ?? { operation: input.operation, idempotencyKey: input.idempotencyKey, status: 'not_found' });
      }
      const fault = faults.shift();
      if (fault === 'lost_before') throw new Error('timeout');
      if (records.has(key)) return done(records.get(key));
      const result = { operation, idempotencyKey: input.idempotencyKey, status: 'completed' };
      if (operation === 'release_stock') {
        const mine = `${tenantId}/${input.reservationId}`;
        if (!reservations.has(mine)) return refused('not_found');
        if (reservations.get(mine) === null) return refused('duplicate_effect');
        for (const [item, qty] of reservations.get(mine)) held.set(item, held.get(item) - qty);
        reservations.set(mine, null);
        result.effectRefs = [input.reservationId];
      } else {
        const want = input.lines.map((l) => [`${tenantId}/${l.itemRef}`, Number(l.quantity)]);
        if (want.some(([item, qty]) => (held.get(item) ?? 0) + qty > stockOnHand)) return refused('insufficient_stock');
        for (const [item, qty] of want) held.set(item, (held.get(item) ?? 0) + qty);
        Object.assign(result, { reservationId: `rsv_${records.size + 1}`, expiresAt: input.expiresAt });
        reservations.set(`${tenantId}/${result.reservationId}`, want);
      }
      records.set(key, result);
      if (fault === 'lost_after') throw new Error('timeout');
      if (fault === 'unknown') return done({ operation, idempotencyKey: input.idempotencyKey, status: 'unknown' });
      return done(result);
    },
  };

  const figures = {
    synthetic: true,
    async forOrder(query) {
      calls.figures.push(query);
      const store = Object.values(stores).find((s) => s.tenantId === query.tenantId);
      const minor = query.lines.reduce((sum, l) => sum + store.items[l.itemRef].unitPriceMinor * Number(l.quantity), 0);
      return { minor, currency: store.currency };
    },
  };

  const payments = {
    synthetic: true,
    async createCheckout(tenantId, request) {
      calls.payments.push({ tenantId, request });
      return {
        checkout_id: 'chk_fake1',
        hosted_url: 'https://pay.example.com/session/fake1',
        expires_at: new Date(now() + request.expires_in_s * 1000).toISOString(),
      };
    },
  };

  const shipping = {
    synthetic: true,
    async capabilities(tenantId) {
      calls.shipping.push(tenantId);
      return (capabilities[tenantId] ?? []).map((c) => ({ ...c }));
    },
  };

  // Each token passes once, as a real check's would.
  const passes = new Set(['person-1', 'person-2', 'person-3']);
  const botCheck = {
    synthetic: true,
    async verify({ token }) {
      return { human: passes.delete(token) };
    },
  };

  return { stock, figures, payments, shipping, botCheck, calls, faults, held };
}
