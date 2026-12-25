// The checkout pages (WEB-046): one address, /checkout, that shows the next step of the browser's own cart: choose the
// delivery, see the total, confirm it, order placed. Each step is a POST to the HTTP surface, which decides everything.
// Cash on delivery is the only way to pay shown: whether a shopper may pay online without a sign-in is an open
// founders' question.
import { deliveryView, orderView } from './checkout-views.mjs';
import { SHIPPING } from './service.mjs';
import { cartView, orderable } from './views.mjs';

// Refusals the checkout page itself can explain and lead on from; any other gets a page of its own.
const ON_PAGE = new Set([
  'delivery_unavailable', 'delivery_not_chosen', 'check_needed', 'cart_locked', 'order_not_placed', 'order_pending', 'cancel_pending', 'hold_expired', 'hold_ending',
  'total_unavailable', 'total_changed', 'quote_needed', 'shipping_unavailable', 'cod_unavailable', 'cod_limit', 'cod_full', 'cod_confirmed', 'payment_started', 'payment_unknown',
]);
const MINUTE_MS = 60 * 1000;

/** The tools are those of one request (pages.mjs). The result gives the methods of a step, or null for no such step. */
export function checkoutRoutes({ page, now, ask, load, html, refused, refuse, go, form }) {
  page.self = '/checkout';

  /** The page for the cart as it is now. `refusal` is what just went wrong, `quote` a total just asked for. */
  async function show(refusal, quote) {
    const shown = await load();
    if (!shown.ok) return refused(shown);
    const { items, cart } = shown;
    if (cart && !cart.ok) return refused(cart);
    if (!cart?.lines.length) return html(200, cartView(page, items, null));
    const status = refusal?.status ?? 200;
    const { state, order, delivery } = cart;
    // The same form again: the order is there already, with this delivery.
    if (refusal?.code === 'cart_locked' && (state === 'open' || refusal.typed.connectionRef === delivery?.connectionRef)) return go('/checkout');
    if (state === 'open') {
      if (!orderable(items, cart.lines)) return go('/cart'); // it says which item, and what to do
      const offer = await ask('GET', '/v1/delivery-options', null, { country: SHIPPING.country });
      if (!offer.ok) return refused(offer);
      const couriers = offer.options.filter((option) => option.cashOnDelivery);
      if (!couriers.length) return refuse(409, 'cod_unavailable');
      return html(status, deliveryView(page, { items, lines: cart.lines, couriers, chosen: delivery?.connectionRef }, refusal));
    }
    const minutes = Math.max(0, Math.floor((Date.parse(order.holdExpiresAt) - now()) / MINUTE_MS));
    return html(status, orderView(page, { items, lines: cart.lines, state, order, courier: delivery?.courier, minutes, quote }, refusal));
  }

  const settle = (refusal) => (ON_PAGE.has(refusal.code) ? show(refusal) : refused(refusal));

  async function total(refusal) {
    const quote = await ask('POST', '/v1/order/cash-quote');
    return quote.ok ? show(refusal, quote) : settle(quote);
  }

  // One form, two requests: the delivery, then the order, which holds the stock. The total follows at once.
  async function order() {
    const { ok, cart, items, ...why } = await load(); // a page that was open before may order what is no longer sold
    if (!ok) return refused(why);
    if (cart?.state === 'open' && !orderable(items, cart.lines)) return go('/cart');
    const sent = form((typed) => ({ ...typed, check: undefined, country: SHIPPING.country }));
    const choice = await ask('PUT', '/v1/cart/delivery', sent);
    if (!choice.ok) return settle({ ...choice, typed: sent.typed });
    return place({ check: sent.typed.check });
  }

  async function place(fields) {
    const placed = await ask('POST', '/v1/order', { body: JSON.stringify(fields) });
    return placed.ok ? total() : settle(placed);
  }

  async function confirm() {
    const done = await ask('POST', '/v1/order/cash', form());
    if (done.ok) return go('/checkout');
    return done.code === 'total_changed' || done.code === 'quote_needed' ? total(done) : settle(done);
  }

  async function cancel() {
    const done = await ask('DELETE', '/v1/order');
    return done.ok ? go('/cart') : settle(done);
  }

  const steps = { order, again: () => place({}), total: () => total(), confirm, cancel };
  return (step) => {
    if (step === undefined) return { GET: () => show() };
    return Object.hasOwn(steps, step) ? { GET: () => show(), POST: steps[step] } : null;
  };
}
