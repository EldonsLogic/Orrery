// HTML of the store pages (WEB-046). No scripts, no inline styles, every text through i18n, every value escaped.
// A page is { lang, self, store, count }: self is the address the page can be opened at again.
import { directionOf, translator } from '../../public/src/i18n.mjs';
import { esc } from '../../public/src/render.mjs';
import { STYLES } from './brand.mjs';
import { texts } from './http.mjs';
import { priced } from './price.mjs';
import { textIn } from './service.mjs';

const t = translator(texts);
/** A text for HTML. `values` are already HTML. */
export const say = (page, key, values = {}) => esc(t(page.lang, key)).replace(/\{(\w+)\}/g, (_, name) => values[name]);

/** The address of a page in the language of the one that links to it. */
export const to = ({ lang }, path) => (lang === 'ar' ? path : `${path}?lang=${lang}`);

export const productPath = (itemRef) => `/product/${encodeURIComponent(itemRef)}`;

/** The store's name, and the language it is written in when that is not the page's. */
export function nameOf(lang, branding) {
  return textIn(lang, branding?.displayName) ?? { text: t(lang, 'pages.store'), lang };
}

/** An item's name. One that is not in the page's language is marked with its own, for the eye and for a screen reader. */
export const itemName = ({ name, nameLang }) => (nameLang ? `<bdi lang="${nameLang}" dir="${directionOf(nameLang)}">${esc(name)}</bdi>` : esc(name));

export const ICON = '<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="8.25"/><path d="M10 5.75v5.5M10 14v.25"/></svg>';

export function shell(page, title, body, problem = false) {
  const { lang, self, store, count } = page;
  const other = lang === 'ar' ? 'en' : 'ar';
  const name = store && `<bdi lang="${store.name.lang}">${esc(store.name.text)}</bdi>`;
  const top = store ? `<a class="store" href="${to(page, '/')}">${name}</a>
<nav><a href="${to(page, '/cart')}"${self === '/cart' ? ' aria-current="page"' : ''}>${count ? say(page, 'pages.cartCount', { count }) : say(page, 'pages.cartLink')}</a>` : '<nav>';
  return `<!doctype html>
<html lang="${lang}" dir="${directionOf(lang)}"${store ? ` data-tenant="${esc(store.slug)}"` : ''}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${problem ? say(page, 'pages.problem', { title }) : title}${store ? ` - ${esc(store.name.text)}` : ''}</title>
${STYLES.map((href) => `<link rel="stylesheet" href="${href}">`).join('\n')}
</head>
<body>
<a class="skip" href="#main">${say(page, 'pages.skip')}</a>
<header>
${top}<a href="${esc(self)}?lang=${other}" lang="${other}" hreflang="${other}">${esc(t(other, 'pages.languageName'))}</a></nav>
</header>
<main id="main" tabindex="-1">
${body}
</main>
</body>
</html>
`;
}

// Whole units and two decimals, from the minor units as text: no rounding, no sum.
export function money(page, { minor, currency }) {
  const digits = String(minor).padStart(3, '0');
  const amount = `${digits.slice(0, -2).replace(/\B(?=(\d{3})+$)/g, ',')}.${digits.slice(-2)}`;
  const code = say(page, `pages.currency.${currency}`);
  return `<bdi class="money">${page.lang === 'ar' ? `${amount} ${code}` : `${code} ${amount}`}</bdi>`;
}

/** A price is written whole or not at all: an item without a readable one is not for sale for now. */
const price = (page, item) => (priced(item)
  ? `<p class="price">${money(page, item.unitPrice)} <span class="muted">${say(page, `pages.per.${item.unit}`)}</span></p>`
  : `<p class="muted">${say(page, 'pages.notForNow')}</p>`);

/** The quantity with its label above and, after a refusal, what is wrong below. `n` keeps the ids apart. */
const quantity = (page, n, value, wrong) => `<div class="field">
<label id="label-${n}" for="quantity-${n}">${say(page, 'pages.quantity')}</label>
<input id="quantity-${n}" name="quantity" value="${esc(value)}" inputmode="numeric" autocomplete="off" aria-labelledby="label-${n} item-${n}"${wrong ? ` aria-invalid="true" aria-describedby="wrong-${n}" autofocus` : ''}>
${wrong ? `<p id="wrong-${n}" class="wrong">${ICON} ${wrong}</p>` : ''}
</div>`;

const hidden = (itemRef) => `<input type="hidden" name="itemRef" value="${esc(itemRef)}">`;
export const notice = (text) => `<p class="notice wrong" role="alert">${ICON} <span>${text}</span></p>`;

export function catalogueView(page, items) {
  const cards = items.map((item) => `<li class="card">
<h2><a href="${to(page, productPath(item.itemRef))}">${itemName(item)}</a></h2>
${price(page, item)}
</li>`);
  const list = cards.length ? `<ul class="items">\n${cards.join('\n')}\n</ul>` : `<p>${say(page, 'pages.noItems')}</p>`;
  return shell(page, say(page, 'pages.items'), `<h1>${say(page, 'pages.items')}</h1>\n${list}`);
}

/** inCart: how many are in the cart now. refusal: { code, typed } after a form that was not taken. */
export function productView(page, item, inCart, refusal) {
  const forSale = priced(item);
  const atField = refusal && AT_FIELD.includes(refusal.code);
  const wrong = atField && say(page, refusal.code === 'invalid_quantity' && !inCart ? 'pages.quantityWrong' : refusal.code);
  const body = `<p><a href="${to(page, '/')}">${say(page, 'pages.items')}</a></p>
<h1 id="item-0">${itemName(item)}</h1>
${refusal && !atField ? notice(say(page, refusal.code)) : ''}
${price(page, item)}
${item.description ? `<p>${esc(item.description)}</p>` : ''}
${inCart ? `<p>${say(page, 'pages.inCart', { count: inCart })}</p>` : ''}
${forSale ? `<form method="post" action="${to(page, '/cart')}">
${hidden(item.itemRef)}
${quantity(page, 0, refusal?.typed.quantity ?? (inCart || 1), wrong)}
<button class="primary">${say(page, inCart ? 'pages.update' : 'pages.add')}</button>
</form>` : ''}`;
  return shell(page, esc(item.name), body, Boolean(refusal));
}

/** The refusals that belong to the quantity field. */
export const AT_FIELD = ['invalid_quantity', 'cart_limit'];
// Why a cart with an order cannot change, by its state; any other state says the order is being placed.
const LOCKED = { cash_confirmed: 'cod_confirmed', payment_unknown: 'payment_unknown', hold_ended: 'hold_expired' };

const OLD_BUTTON = ['order_changed', 'order_closed'];

const changeable = (item) => Boolean(item) && priced(item);
/** Whether every line of a cart can be ordered: the store has the item, and its price can be read. */
export const orderable = (items, lines) => lines.every(({ itemRef }) => changeable(items.find((item) => item.itemRef === itemRef)));

export function cartView(page, items, cart, refusal) {
  const title = say(page, 'pages.cart');
  const link = `<p><a class="button" href="${to(page, '/')}">${say(page, 'pages.toStore')}</a></p>`;
  const next = (key) => `<p><a class="button primary" href="${to(page, '/checkout')}">${say(page, key)}</a></p>`;
  const itemOf = (itemRef) => items.find((item) => item.itemRef === itemRef);
  // A change from a tab that was open before: the line, or only its field, may be gone from the page.
  const line = refusal && cart?.lines.find(({ itemRef }) => itemRef === refusal.typed.itemRef);
  const noField = line ? !changeable(itemOf(line.itemRef)) && 'pages.lineOff' : refusal?.typed?.itemRef && 'pages.leftCart';
  const oldButton = OLD_BUTTON.includes(refusal?.code) && 'order_changed'; // of the checkout, and the cart is empty now
  const gone = oldButton || noField ? notice(say(page, oldButton || noField)) : '';
  const earlier = cart?.earlier ? `<p><a href="${to(page, '/checkout/earlier')}">${say(page, 'pages.toEarlier')}</a></p>\n` : '';
  if (!cart?.lines.length) return shell(page, title, `<h1>${title}</h1>\n${gone}\n<p>${say(page, 'pages.emptyCart')}</p>\n${earlier}${link}`, Boolean(refusal));
  const open = cart.state === 'open';
  const lines = cart.lines.map(({ itemRef, quantity: count }, n) => {
    const item = itemOf(itemRef);
    const mine = line?.itemRef === itemRef;
    const change = `<form method="post" action="${to(page, '/cart/line')}">
${hidden(itemRef)}
${quantity(page, n, mine ? refusal.typed.quantity ?? '' : count, mine && say(page, refusal.code))}
<button id="update-${n}" aria-labelledby="update-${n} item-${n}">${say(page, 'pages.update')}</button>
</form>`;
    return `<li class="card">
<h2 id="item-${n}">${item ? `<a href="${to(page, productPath(itemRef))}">${itemName(item)}</a>` : say(page, 'pages.itemGone')}</h2>
${item ? price(page, item) : ''}
${!open ? `<p>${say(page, 'pages.count', { count })}</p>` : `<div class="actions">
${changeable(item) ? change : ''}
<form method="post" action="${to(page, '/cart/line')}">${hidden(itemRef)}<input type="hidden" name="quantity" value="0">
<button class="quiet" id="remove-${n}" aria-labelledby="remove-${n} item-${n}">${say(page, 'pages.remove')}</button></form>
</div>`}
</li>`;
  });
  const why = open ? '' : notice(say(page, LOCKED[cart.state] ?? 'cart_locked'));
  const onward = !open ? next('pages.toOrder')
    : cart.noDelivery ? `<p>${say(page, cart.noDelivery)}</p>`
    : orderable(items, cart.lines) ? `<p>${say(page, 'pages.totalNext')}</p>\n${next('pages.toCheckout')}`
    : `<p>${say(page, 'pages.removeFirst')}</p>`;
  return shell(page, title, `<h1>${title}</h1>\n${why}${gone}\n<ul class="lines">\n${lines.join('\n')}\n</ul>\n${onward}\n${earlier}${link}`, Boolean(refusal));
}

const TITLES = {
  store_not_found: 'noStore', cart_not_found: 'cartExpired', item_not_found: 'noItem', page_not_found: 'noPage',
  too_many_requests: 'tooMany', visitor_limit: 'tooMany', store_busy: 'busy',
  out_of_stock: 'soldOut', store_closed: 'closed', cod_unavailable: 'noCash',
  item_off_sale: 'offSale', delivery_not_offered: 'noDelivery', receiver_closed: 'noDelivery', shipping_unavailable: 'noDelivery', region_unsupported: 'noDelivery',
};
// Where the surface's own sentence speaks of a list the page does not show.
const TEXTS = { cart_not_found: 'pages.cartExpiredText', item_not_found: 'pages.noItemText', item_off_sale: 'pages.removeFirst' };

/** What happened, and one way on: the same page again when waiting helps, else the cart while buying, else the store. */
export function errorView(page, { code, status }) {
  const waiting = status === 429 || status === 503;
  const title = say(page, `pages.titles.${TITLES[code] ?? (status === 503 ? 'unavailable' : 'other')}`);
  const buying = page.self === '/checkout';
  const on = waiting ? [page.self, 'pages.openAgain'] : buying && code !== 'cart_not_found' ? ['/cart', 'pages.toCart'] : ['/', 'pages.toStore'];
  const link = code === 'store_not_found' ? '' : `\n<p><a class="button" href="${esc(to(page, on[0]))}">${say(page, on[1])}</a></p>`;
  return shell(page, title, `<h1>${title}</h1>\n<p role="alert">${say(page, (!(buying && code === 'item_not_found') && TEXTS[code]) || code)}</p>${link}`, true);
}
