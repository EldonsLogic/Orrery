# Session log: web-046-store-pages

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-046

## Summary
The store has its own pages from the catalogue to the cart, in Arabic and English, on top of the HTTP surface of #1057. The checkout pages follow in a pull request of their own; the row stays `doing`.

## Files touched
- `web/storefront/src/pages.mjs`: the pages' addresses, the browser's form as a request to the surface, redirects and refusals.
- `web/storefront/src/views.mjs`: the HTML of catalogue, product, cart and the plain error pages.
- `web/storefront/src/brand.mjs`, `web/storefront/static/store.css`: served styles and fonts, and the store's colours.
- `web/storefront/messages/{ar,en}.json`: the pages' texts under `pages`.
- `web/storefront/fixtures/stores.json`: display names, descriptions and colours made with `derive_tenant_theme.py`.
- `web/storefront/src/http.mjs`: five names exported (`texts`, `COOKIE`, `MAX_BODY`, `FINISHED`, `hostTable`), nothing decided differently. `src/service.mjs`: the catalogue passes on an item's description; an item the store stopped selling can be taken out of a cart (its refusal text already said so, the service refused it).
- `web/storefront/src/server.mjs`: the local server shows the pages.
- `web/public/src/{i18n,render}.mjs`: `translator` and `esc` exported, so the storefront uses them instead of a copy.
- `web/storefront/README.md`, `docs/PLAN.md`: what is built and what is left.
- Tests: `web/storefront/src/{pages,brand,service}.test.mjs`.

## Findings of the partner side's review (2026-12-26, Claude Sonnet 5.5: 1 Medium, 3 Low)
- Medium: an item named in one language shows that name on the other language's pages, marked with its own language and direction; an item without a name is left out, cannot be bought, and its id is in the log. One such item no longer stops the store.
- Low, an old page and an unreadable price: closed one pull request up, in #1078, where the service refuses such an item; #1078 has the test. Here the README says what the service does today.
- Low, 0 for an item that is not in the cart: refused at the field by `POST /v1/cart`; Remove uses another route and still works.
- Low, comments in the served styles: a browser gets the styles without comments, so also the shared fonts and tokens files need no change.
- Merged #1057's new head: `STOREFRONT_MODE=local` starts the pages.

## Decisions
- The pages ask the HTTP surface with the browser's own host, `Origin`, cookie and address. No rule about stores, limits, prices or carts is written twice.
- Two pull requests: catalogue to cart here, checkout next.
- No sum of our own: the cart shows each price and number, and the total comes from the books side at the order.
- Paying online is not shown. Whether a shopper may pay without signing in is an open founders' question.

## Checks
- 132 storefront tests passed at the first push. The tests for a removed item and for links to another site were red before their fix. 49 rules, a list made by the author and kept outside the repository, were taken out one at a time in a copy; each turned a test red. The first review found rules that were not on that list.
- Browser (Chromium): every page in both languages at 375 and 1280 px, at 320 px, and at 320 by 256 px, the layout of a 1280 by 1024 window at 400 % zoom; dark theme at 375 px. No sideways scrolling, no accessibility finding (axe-core 4.14.1), a visible ring at every keyboard stop. The `Secure` cart cookie works on `http://*.localhost`.
- Not checked: Safari and Firefox, a screen reader, a real phone, the Arabic by a native reader.

## First review (at 4096064d6, a different model), taken in with one push
- A made-up `Origin` and seven more rules had no test: they have one now. 102 rules on the author's list, each turns a test red.
- A change from an old tab whose line, or its field, is no longer on the page now says what happened and what to do.
- A price the pages cannot read (a fraction, a negative number, an unknown currency or unit) is never printed. The item is "not available for now" and cannot be bought from a page; before, one unknown currency closed the whole store.
- Every price says its unit: piece, kilogram, gram, litre, metre or box. The list is this service's own, because the contract leaves the unit open.
- The pages write their own refusals and failures, unreadable prices and refused colours to the log, without the address, the cookie or anything the shopper wrote.
- A store's colours are measured at the start: 4.5 to 1 for words, 3 to 1 for the edge of a button, in both themes and on every tint. If one fails, the store gets the platform's look in both themes. `ratio` and `mix` moved out of `web/scripts/check-contrast.mjs` into `web/scripts/contrast.mjs`, because that file reads the whole design system when it is loaded.
- Looked at again in Chromium: 18 states, both languages, both themes, 375 and 1280 px, 320 px and 400 % zoom. No sideways scrolling and no axe-core finding. Seen there and changed: the sentence for a refused change did not say which item it meant.

## Tokens or cost
Unknown.

## Next step
WEB-046: the checkout pages on this branch (delivery choice, person check, cash total and confirmation, order placed, sold out meanwhile, store closed).
