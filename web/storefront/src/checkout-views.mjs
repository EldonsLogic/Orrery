// HTML of the checkout pages (WEB-046). Same rules as views.mjs. The one amount here is the books side's figure.
import { esc } from '../../public/src/render.mjs';
import { ICON, itemName, money, notice, say, shell, to } from './views.mjs';

const hidden = (name, value) => `<input type="hidden" name="${name}" value="${esc(value)}">`;
/** Each button names the order its page is about: the page may still be open when the browser has another one. */
const button = (page, step, key, orderId, { main = false, fields = '' } = {}) => `<form method="post" action="${to(page, `/checkout/${step}`)}">${hidden('orderId', orderId)}${fields}
<button${main ? ' class="primary"' : ''}>${say(page, key)}</button></form>`;

/** What is in the order. No price here: the total stands for all of it. */
const itemList = (page, items, lines) => `<h2>${say(page, 'pages.itemsHeading')}</h2>
<ul class="order">
${lines.map(({ itemRef, quantity }) => {
    const item = items.find((i) => i.itemRef === itemRef);
    return `<li>${item ? itemName(item) : say(page, 'pages.itemGone')} <span class="muted">${say(page, 'pages.count', { count: quantity })}</span></li>`;
  }).join('\n')}
</ul>`;

/** couriers: the ones that take cash. chosen: the connection chosen before, or on the form that was refused. minutes: to confirm. */
export function deliveryView(page, { items, lines, couriers, chosen, minutes }, refusal) {
  const title = say(page, 'pages.checkout');
  // Nothing chosen: the surface can only say that "this" option is gone, so the page says what is missing.
  const code = refusal?.code === 'delivery_unavailable' && !refusal.typed?.connectionRef ? 'delivery_not_chosen' : refusal?.code;
  const atField = code === 'delivery_unavailable' || code === 'delivery_not_chosen';
  const picked = couriers.length === 1 ? couriers[0].connectionRef : chosen;
  const options = couriers.map(({ connectionRef, courier }, n) => `<label class="option"><input type="radio" name="connectionRef" value="${esc(connectionRef)}"${connectionRef === picked ? ' checked' : ''}${atField && n === 0 ? ' autofocus' : ''}> ${esc(courier)}</label>`);
  return shell(page, title, `<p><a href="${to(page, '/cart')}">${say(page, 'pages.toCart')}</a></p>
<h1>${title}</h1>
${code && !atField ? notice(say(page, code)) : ''}
${itemList(page, items, lines)}
<form method="post" action="${to(page, '/checkout/order')}">
<fieldset${atField ? ' aria-describedby="wrong-delivery"' : ''}><legend>${say(page, 'pages.delivery')}</legend>
${options.join('\n')}
${atField ? `<p id="wrong-delivery" class="wrong">${ICON} ${say(page, code)}</p>` : ''}
</fieldset>
<h2>${say(page, 'pages.payment')}</h2>
<p>${say(page, 'pages.cash')}</p>
<p>${say(page, 'pages.holdText', { count: minutes })}</p>
<button class="primary">${say(page, 'pages.continue')}</button>
</form>`, Boolean(refusal));
}

const fact = (page, key, value) => `<div><dt>${say(page, key)}</dt><dd>${value}</dd></div>`;

// What to say, and what can be pressed, when the order is neither held nor confirmed.
const STATES = {
  placing: ['order_pending', 'again', 'pages.tryAgain'],
  cancelling: ['cancel_pending', 'cancel', 'pages.tryAgain'],
  hold_ended: ['hold_expired', 'cancel', 'pages.startAgain'],
  payment_started: ['payment_started'],
  payment_unknown: ['payment_unknown'],
};

// A button of a page that was open before, where the surface's own sentence would mislead: what is true by the state now.
// An order that is on its way, or has to be started again, says that.
const OTHER = { held: 'order_changed', cash_confirmed: 'order_changed' };
const LATE = { order_not_placed: {}, order_changed: OTHER, order_closed: OTHER, cart_locked: { held: 'pages.choiceKept', cash_confirmed: 'cod_confirmed' } };

/** An order by its state. quote: { quoteId, amountDue } when the total was just asked for. minutes: left to confirm it. */
export function orderView(page, { items, lines, state, order, courier, minutes, quote }, refusal) {
  const done = state === 'cash_confirmed';
  const ending = state === 'held' && !(minutes >= 1); // the service still takes the last seconds; the page promises none
  const [why, step, key] = ending ? ['hold_ending', 'cancel', 'pages.cancel'] : STATES[state] ?? [];
  const late = refusal && Object.hasOwn(LATE, refusal.code) ? LATE[refusal.code][state] : refusal?.code;
  const code = ending ? why : late ?? why;
  const title = say(page, done ? 'pages.confirmed' : quote && !ending ? 'pages.confirmTitle' : 'pages.orderOpen');
  const amount = quote?.amountDue ?? order.amountDue;
  const facts = [
    done && fact(page, 'pages.orderNumber', `<bdi>${esc(order.orderId)}</bdi>`),
    courier && fact(page, 'pages.courier', esc(courier)),
    amount && fact(page, 'pages.total', money(page, amount)),
  ].filter(Boolean);
  const { orderId } = order;
  const actions = state === 'held' && !ending ? `<p>${say(page, 'pages.minutes', { count: minutes })}</p>
<div class="actions">
${quote ? button(page, 'confirm', 'pages.confirm', orderId, { main: true, fields: hidden('quoteId', quote.quoteId) }) : button(page, 'total', 'pages.continue', orderId, { main: true })}
${button(page, 'cancel', 'pages.cancel', orderId)}
</div>` : step ? button(page, step, key, orderId, { main: true }) : '';
  return shell(page, title, `<h1>${title}</h1>
${code ? notice(say(page, code)) : done ? `<p role="status">${say(page, 'pages.confirmedText')}</p>` : ''}
${itemList(page, items, lines)}
${facts.length ? `<dl>${facts.join('\n')}</dl>` : ''}
${actions}
${done ? `<p><a class="button" href="${to(page, '/')}">${say(page, 'pages.toStore')}</a></p>` : ''}`, Boolean(refusal));
}
