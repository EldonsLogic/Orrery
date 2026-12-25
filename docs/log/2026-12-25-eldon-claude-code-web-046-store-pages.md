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
- `web/storefront/src/http.mjs`: four names exported, nothing decided differently. `src/service.mjs`: the catalogue passes on an item's description; an item the store stopped selling can be taken out of a cart (its refusal text already said so, the service refused it).
- `web/storefront/src/server.mjs`: the local server shows the pages.
- `web/public/src/{i18n,render}.mjs`: `translator` and `esc` exported, so the storefront uses them instead of a copy.
- `web/storefront/README.md`, `docs/PLAN.md`: what is built and what is left.
- Tests: `web/storefront/src/{pages,brand,service}.test.mjs`.

## Decisions
- The pages ask the HTTP surface with the browser's own host, `Origin`, cookie and address. No rule about stores, limits, prices or carts is written twice.
- Two pull requests: catalogue to cart here, checkout next.
- No sum of our own: the cart shows each price and number, and the total comes from the books side at the order.
- Paying online is not shown. Whether a shopper may pay without signing in is an open founders' question.

## Checks
- 132 storefront tests pass. The tests for a removed item and for links to another site were red before their fix. 49 rules were taken out one at a time in a copy; each turned a test red. The first pass found four without a test and those got one.
- Browser (Chromium): every page in both languages at 375 and 1280 px, at 320 px, and at 320 by 256 px, the layout of a 1280 by 1024 window at 400 % zoom; dark theme at 375 px. No sideways scrolling, no accessibility finding (axe-core 4.14.1), a visible ring at every keyboard stop. The `Secure` cart cookie works on `http://*.localhost`.
- Not checked: Safari and Firefox, a screen reader, a real phone, the Arabic by a native reader.

## Tokens or cost
Unknown.

## Next step
WEB-046: the checkout pages on this branch (delivery choice, person check, cash total and confirmation, order placed, sold out meanwhile, store closed).
