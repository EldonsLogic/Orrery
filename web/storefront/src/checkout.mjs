// The checkout pages (WEB-046): one address, /checkout, that shows the next step of the browser's own cart: choose the
// delivery, see the total, confirm it, order placed. Each step is a POST to the HTTP surface, which decides everything.
// Cash on delivery is the only way to pay shown: whether a shopper may pay online without a sign-in is an open
// founders' question.
import { deliveryView, orderView } from './checkout-views.mjs';
import { CONFIRM_MS, SHIPPING } from './service.mjs';
import { cartView, orderable } from './views.mjs';

// Refusals the checkout page itself can explain and lead on from; any other gets a page of its own.
const ON_PAGE = new Set([
  'delivery_unavailable', 'delivery_not_chosen', 'check_needed', 'cart_locked', 'order_not_placed', 'order_changed', 'order_closed', 'order_pending', 'cancel_pending', 'hold_expired', 'hold_ending',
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
    // An old page about the order this browser made before its present cart: that order is the answer.
    if (refusal?.code === 'order_changed' && cart?.earlier && cart.earlier.order.orderId === refusal.typed.orderId) return go('/checkout/earlier');
    const status = refusal?.status ?? 200;
    if (!cart?.lines.length) return html(status, cartView(page, items, cart, refusal));
    const { state, order, delivery } = cart;
    // The same form again: the order is there already, with this delivery.
    if (refusal?.code === 'cart_locked' && (state === 'open' || refusal.typed.connectionRef === delivery?.connectionRef)) return go('/checkout');
    if (state === 'open') {
      if (!orderable(items, cart.lines)) return go('/cart'); // it says which item, and what to do
      const offer = await ask('GET', '/v1/delivery-options', null, { country: SHIPPING.country });
      if (!offer.ok) return refused(offer);
      const couriers = offer.options.filter((option) => option.cashOnDelivery);
      if (!couriers.length) return refuse(409, 'cod_unavailable');
      return html(status, deliveryView(page, { items, lines: cart.lines, couriers, chosen: delivery?.connectionRef, minutes: CONFIRM_MS / MINUTE_MS }, refusal));
    }
    const minutes = Math.floor((Date.parse(order.confirmBy) - now()) / MINUTE_MS);
    return html(status, orderView(page, { items, lines: cart.lines, state, order, courier: delivery?.courier, minutes, quote }, refusal));
  }

  /** The order of the browser's cart before the present one: confirmed, so final. */
  async function earlier() {
    page.self = '/checkout/earlier';
    const { ok, items, cart, ...why } = await load();
    if (!ok) return refused(why);
    if (!cart?.earlier) return go('/checkout');
    return html(200, orderView(page, { ...cart.earlier, items, courier: cart.earlier.delivery?.courier }));
  }

  const settle = (refusal) => (ON_PAGE.has(refusal.code) ? show(refusal) : refused(refusal));

  // A button of an order names it. One that does not is sent on with an empty name, which is no order's.
  const ofOrder = () => form((typed) => ({ orderId: '', ...typed }));
  async function press(method, path, done) {
    const sent = ofOrder();
    const result = await ask(method, path, sent);
    return done({ ...result, typed: sent.typed });
  }

  const totalled = (quote, refusal) => (quote.ok ? show(refusal, quote) : settle(quote));
  const total = async (refusal) => totalled(await ask('POST', '/v1/order/cash-quote'), refusal);

  // One form, two requests: the delivery, then the order, which holds the stock. The total follows at once.
  async function order() {
    const { ok, cart, items, ...why } = await load(); // a page that was open before may order what is no longer sold
    if (!ok) return refused(why);
    if (cart?.state === 'open' && !orderable(items, cart.lines)) return go('/cart');
    const sent = form((typed) => ({ ...typed, check: undefined, country: SHIPPING.country }));
    const choice = await ask('PUT', '/v1/cart/delivery', sent);
    if (!choice.ok) return settle({ ...choice, typed: sent.typed });
    return placed({ ...(await ask('POST', '/v1/order', { body: JSON.stringify({ check: sent.typed.check }) })), typed: sent.typed });
  }

  const placed = (result) => (result.ok ? total() : settle(result));

  function confirmed(result) {
    if (result.ok) return go('/checkout');
    return result.code === 'total_changed' || result.code === 'quote_needed' ? total(result) : settle(result);
  }

  // The second click on "Cancel" finds what the first one did.
  const cancelled = (result) => (result.ok || result.code === 'order_closed' ? go('/cart') : settle(result));

  const steps = {
    order,
    again: () => press('POST', '/v1/order', placed),
    total: () => press('POST', '/v1/order/cash-quote', totalled),
    confirm: () => press('POST', '/v1/order/cash', confirmed),
    cancel: () => press('DELETE', '/v1/order', cancelled),
  };
  return (step) => {
    if (step === undefined) return { GET: () => show() };
    if (step === 'earlier') return { GET: earlier };
    return Object.hasOwn(steps, step) ? { GET: () => show(), POST: steps[step] } : null;
  };
}
