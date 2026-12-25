// HTML of the checkout pages (WEB-046). Same rules as views.mjs. The one amount here is the books side's figure.
import { esc } from '../../public/src/render.mjs';
import { ICON, money, notice, say, shell, to } from './views.mjs';

const button = (page, step, key, { main = false, fields = '' } = {}) => `<form method="post" action="${to(page, `/checkout/${step}`)}">${fields}
<button${main ? ' class="primary"' : ''}>${say(page, key)}</button></form>`;

/** What is in the order. No price here: the total stands for all of it. */
const itemList = (page, items, lines) => `<h2>${say(page, 'pages.itemsHeading')}</h2>
<ul class="order">
${lines.map(({ itemRef, quantity }) => {
    const item = items.find((i) => i.itemRef === itemRef);
    return `<li>${item ? esc(item.name) : say(page, 'pages.itemGone')} <span class="muted">${say(page, 'pages.count', { count: quantity })}</span></li>`;
  }).join('\n')}
</ul>`;

/** couriers: the ones that take cash. chosen: the connection chosen before, or on the form that was refused. */
export function deliveryView(page, { items, lines, couriers, chosen }, refusal) {
  const title = say(page, 'pages.checkout');
  // Nothing chosen: the surface can only say that "this" option is gone, so the page says what is missing.
  const code = refusal?.code === 'delivery_unavailable' && !refusal.typed?.connectionRef ? 'delivery_not_chosen'
    : refusal?.code === 'order_not_placed' ? 'pages.noOrder' : refusal?.code;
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
<p>${say(page, 'pages.holdText')}</p>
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
const LATE = { order_not_placed: {}, cart_locked: { held: 'pages.choiceKept', cash_confirmed: 'cod_confirmed' } };

/** An order by its state. quote: { quoteId, amountDue } when the total was just asked for. */
export function orderView(page, { items, lines, state, order, courier, minutes, quote }, refusal) {
  const done = state === 'cash_confirmed';
  const [why, step, key] = STATES[state] ?? [];
  const code = (refusal && Object.hasOwn(LATE, refusal.code) ? LATE[refusal.code][state] : refusal?.code) ?? why;
  const title = say(page, done ? 'pages.confirmed' : quote ? 'pages.confirmTitle' : 'pages.orderOpen');
  const amount = quote?.amountDue ?? order.amountDue;
  const facts = [
    done && fact(page, 'pages.orderNumber', `<bdi>${esc(order.orderId)}</bdi>`),
    courier && fact(page, 'pages.courier', esc(courier)),
    amount && fact(page, 'pages.total', money(page, amount)),
  ].filter(Boolean);
  const actions = state === 'held' ? `<p>${say(page, 'pages.minutes', { count: minutes })}</p>
<div class="actions">
${quote ? button(page, 'confirm', 'pages.confirm', { main: true, fields: `<input type="hidden" name="quoteId" value="${esc(quote.quoteId)}">` }) : button(page, 'total', 'pages.continue', { main: true })}
${button(page, 'cancel', 'pages.cancel')}
</div>` : step ? button(page, step, key, { main: true }) : '';
  return shell(page, title, `<h1>${title}</h1>
${code ? notice(say(page, code)) : done ? `<p role="status">${say(page, 'pages.confirmedText')}</p>` : ''}
${itemList(page, items, lines)}
${facts.length ? `<dl>${facts.join('\n')}</dl>` : ''}
${actions}
${done ? `<p><a class="button" href="${to(page, '/')}">${say(page, 'pages.toStore')}</a></p>` : ''}`, Boolean(refusal));
}
