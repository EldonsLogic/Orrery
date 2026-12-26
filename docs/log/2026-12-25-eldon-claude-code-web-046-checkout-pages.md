# Session log: web-046-checkout-pages

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-046

## Summary
A shopper can go from the cart to a placed cash on delivery order in the store's own pages, in Arabic and English, on fixtures and fakes. Stacked on #1077; the row stays `doing`.

## Files touched
- `web/storefront/src/checkout.mjs`, `checkout-views.mjs`: the checkout's steps and their HTML.
- `web/storefront/src/pages.mjs`: hands `/checkout` on, with the tools of one request. `views.mjs`: the way from the cart to the checkout, and titles for the new refusals.
- `web/storefront/src/service.mjs`: a cart remembers its courier's name, so an order's page asks no courier; an order with an item the store stopped selling is refused by name (before, it broke and answered "not available"), and an item without a readable price is not sold (`src/price.mjs`). `src/http.mjs`: the cart's answer names the courier in the shopper's language.
- `web/storefront/messages/{ar,en}.json`, `static/store.css`, `README.md`, `docs/PLAN.md`.
- Tests: `src/checkout.test.mjs`; `src/test-browser.mjs` holds the test browser that was inside `pages.test.mjs`.

## Decisions
- Cash on delivery is the only way to pay shown, and only couriers that take cash are listed. Paying online without a sign-in stays an open founders' question.
- One form chooses the delivery and holds the stock; the total comes at once, and nothing is ordered before "Confirm order".
- Opening a page never changes anything: the total is asked for by a button, because the surface takes it as a change and the pages never make up an `Origin`.

## Checks
- 170 storefront tests pass. 77 rules of this slice, a list the author made and keeps outside the repository, were taken out one at a time in a copy; each turned a test red. The first pass found five without a test and those got one.
- Browser (Chromium): 14 checkout states in both languages at 375 and 1280 px; the main ones at 320 px, at the layout of 400 % zoom and in the dark theme. No sideways scrolling, no accessibility finding (axe-core 4.14.1), a visible ring at every keyboard stop.
- Not checked: Safari and Firefox, a screen reader, a real phone, real ports, a real person check, the Arabic by a native reader.

## After the two reviews of #1077 (final at c6d1cc780), merged in here
- **An item whose price cannot be read is not sold.** The rule moved into the service (`src/price.mjs`, used by the pages too), so it holds for pages that were open before and for `/v1`: it cannot be added or raised (`item_off_sale`, in both languages), no order is placed with it, and the books side is not asked for a total, also when the price is damaged after the hold. It can be taken out of the cart, and a held order can be cancelled. Before this, a price damaged between the page and the order was ordered.
- The cart says which item is not available and asks to remove it before the checkout. If the pages cannot see what is in the cart, the order is refused.
- **Old checkout pages.** Every button was pressed in every state of the order. Three gave no reason or a wrong one and now say what is true: the order was cancelled meanwhile, it was placed with another courier, it was confirmed. While an order was still on its way, one text said "place your order"; it now says that the order is on its way.
- New tests for the points of the first review on the checkout pages: a form without an `Origin` or with two, damaged totals, the pages' own log without a word of the shopper.
- Looked at in Chromium in both languages at 375 and 1280 px, 320 px, 400 % zoom and the dark theme: no sideways scrolling, no axe-core finding.

## After the first review of #1078 (at 360a9827c: 2 Medium, 3 Low)
Every point was a failing test first.
- **Minutes left.** The page counted to the end of the 30-minute hold, but the service takes a confirmation for 20. The service now says until when (`confirmBy`, the same value it refuses by) and the page counts to that. In the last minute it offers only to cancel, and the sentence before the order says 20 minutes.
- **Old pages.** "Nothing was ordered" could be read after that very order was confirmed. Every button now names the order its page is about. If this browser confirmed that order, the button leads to it (`/checkout/earlier`); if it was closed without a confirmation, the page says so; otherwise it says that the page is out of date and that a confirmed order still stands. This also closes a worse case found on the way: an old "Cancel" could cancel the next order, or lead to the cart as if the confirmed order were cancelled.
- **"Try again"** on an old page goes on with its own order only, so it no longer holds stock anew after a cancel.
- **A store that cannot deliver** says so in the cart and shows no way to the checkout.
- **Outside local mode** delivery and cash orders are refused (`receiver_closed`) until the pages ask for the receiver's name, phone and address.
- All other sentences with a number or a "nothing changed" were read again. Four were changed: the cart that is gone (a confirmed order still stands), the item that is not in the cart, the cart with an open order, the length of the hold.
- 182 storefront tests pass. 133 rules of this slice, taken out one at a time in a copy, each turn a test red; seven had no test at first and got one.
- Chromium: 13 changed states in both languages at 375 and 1280 px, 320 px, 400 % zoom and the dark theme: no sideways scrolling, no axe-core finding.
- Known limit: the page has no script, so the minutes are those of the moment it was opened. A late "Confirm" is refused with the reason.

## After the partner side's review of #1078 (2026-12-26, Claude Sonnet 5.5: 4 Low)
- Low 1: a courier that goes between the choice and the order: the page now says that this option is gone, no longer that none was chosen.
- Low 2: a confirmation that waited while the shopper cancelled answers `order_closed`; one whose hold ran out still answers `hold_expired`.
- Low 3, with the Medium of #1057: outside local mode every order is refused with `store_closed` before the person check, because neither online payment nor delivery is open there. The two tests that let an Egyptian store with an issuer place such an order now assert the refusal and that no stock is held. The rules for the day cash opens there stay in the code: `takesCash` in `http.mjs` and `cashOnly` in the service, each with a test. The refusal without a bot check stays too, but no request reaches it now, so its test left with the orders.
- Low 4: the README says that the delivery form sent again after a cancel places a new order; a test shows that it confirms nothing.
- The Low of #1077 about an old page and an unreadable price is closed here by the price rule of the service: "a page that was open before cannot put an item without a readable price in the cart" in `checkout.test.mjs`.
- Merged #1077's new head: marked names on the checkout too, and an item that lost its name is not ordered.

## Tokens or cost
Unknown.

## Next step
WEB-046: what `web/storefront/README.md` lists under "Not built yet". The receiver's name, phone and address come before any real order and need durable storage first.
