// In-memory stand-ins for the four ports, for tests and local work only. Synthetic data.
// `faults` is a queue consumed by reserve_stock: 'lost_before' | 'lost_after' | 'unknown'.
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';

const SHIPPING = JSON.parse(readFileSync(new URL('../fixtures/shipping.json', import.meta.url), 'utf8'));

export function createFakes({ stores, stockOnHand = 10, now = Date.now, capabilities = SHIPPING } = {}) {
  const records = new Map(); // tenantId/idempotencyKey -> result
  const held = new Map(); // tenantId/itemRef -> quantity
  const calls = { stock: [], figures: [], payments: [], shipping: [] };
  const faults = [];
  const done = (result) => ({ ok: true, result, auditId: 'aud_fake00000001', replayed: false });

  const stock = {
    async call(request) {
      calls.stock.push(request);
      const { context: { tenantId }, operation, input } = request;
      const key = `${tenantId}/${input.idempotencyKey}`;
      if (operation === 'get_outcome') {
        return done(records.get(key) ?? { operation: 'reserve_stock', idempotencyKey: input.idempotencyKey, status: 'not_found' });
      }
      const fault = faults.shift();
      if (fault === 'lost_before') throw new Error('timeout');
      if (records.has(key)) return done(records.get(key));
      const want = input.lines.map((l) => [`${tenantId}/${l.itemRef}`, Number(l.quantity)]);
      if (want.some(([item, qty]) => (held.get(item) ?? 0) + qty > stockOnHand)) {
        return { ok: false, error: { code: 'insufficient_stock', retryable: false, messageKey: 'bo.error.insufficient_stock' }, auditId: 'aud_fake00000002' };
      }
      for (const [item, qty] of want) held.set(item, (held.get(item) ?? 0) + qty);
      const result = {
        operation, idempotencyKey: input.idempotencyKey, status: 'completed',
        reservationId: `rsv_${records.size + 1}`, expiresAt: input.expiresAt,
      };
      records.set(key, result);
      if (fault === 'lost_after') throw new Error('timeout');
      if (fault === 'unknown') return done({ operation, idempotencyKey: input.idempotencyKey, status: 'unknown' });
      return done(result);
    },
  };

  const figures = {
    async forOrder(query) {
      calls.figures.push(query);
      const store = Object.values(stores).find((s) => s.tenantId === query.tenantId);
      const minor = query.lines.reduce((sum, l) => sum + store.items[l.itemRef].unitPriceMinor * Number(l.quantity), 0);
      return { minor, currency: store.currency };
    },
  };

  const payments = {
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
    async capabilities(tenantId) {
      calls.shipping.push(tenantId);
      return (capabilities[tenantId] ?? []).map((c) => ({ ...c }));
    },
  };

  return { stock, figures, payments, shipping, calls, faults, held };
}
