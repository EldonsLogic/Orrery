# web/storefront

Status: five slices on fixtures and fakes (WEB-046); HTTP surface and store pages for this machine and for tests only, not deployed
Owner: eldon

The storefront service ([ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md) items 21 and 24): catalogue, cart, delivery choice, stock hold, hosted-checkout handoff and cash on delivery. It creates orders only. Order totals, tax, invoices and e-invoicing come from the books side; payment status comes from the payments service.

## Parts
- `src/service.mjs`: the service. Four injected ports: stock ([business operations](../../contracts/business-operations.md)), order figures, payments ([payments connector](../../contracts/connector-payments.md)) and shipping ([shipping connector](../../contracts/shipping-connector.md)).
- `src/price.mjs`: which published prices can be used, with the listed currencies and units.
- `src/http.mjs`: the HTTP surface (JSON): store by host name, cart cookie, limits, bot check, one plain message per refusal.
- `src/pages.mjs`, `src/views.mjs`: the store's own pages on top of the HTTP surface: requests and routes, and their HTML.
- `src/checkout.mjs`, `src/checkout-views.mjs`: the same for the checkout.
- `src/brand.mjs`, `static/store.css`: the styles and fonts a page may load, and the store's colours.
- `src/limits.mjs`: limits per visitor, per store and in total.
- `src/server.mjs`: a server on the loopback address with made-up data.
- `src/fakes.mjs`: in-memory ports for tests. The order-figures port has no contract yet, and the shipping contract has no operation that lists a tenant's connections; both port shapes are placeholders.
- `fixtures/shipping.json`: synthetic courier connections (`capability` objects).
- `fixtures/stores.json`: two synthetic stores, their host names, display names and colours. The tenant comes from this configuration, never from the caller.
- `messages/{ar,en}.json`: text for every refusal code, the couriers' names and, under `pages`, the texts of the pages.

## Routes
Every answer is JSON: `{ ok: true, ... }`, or `{ ok: false, code, message }` with the message in Arabic, or in English with `?lang=en`.

| Route | Does |
|---|---|
| `GET /v1/catalogue` | items and published prices, for display; a name that is there in the other language only comes with `nameLang`, and an item without a name is left out |
| `POST /v1/cart` `{itemRef, quantity}`, `GET /v1/cart` | start a cart with its first item (or set that line in the browser's own cart, where 0 is taken only for an item that is in it); show cart, order and state, with `order.confirmBy` (the last moment a cash order can be confirmed), `noDelivery` (the code that says why this store cannot deliver, or null) and `earlier` (the browser's cart before this one, when its order is final) |
| `PUT /v1/cart/lines` `{itemRef, quantity}` | set one line; 0 removes it |
| `GET /v1/delivery-options?country=EG`, `PUT /v1/cart/delivery` `{country, connectionRef}` | couriers, and the choice |
| `POST /v1/order` `{check}` | place the order: holds the stock; `check` is the bot check's token |
| `DELETE /v1/order` | cancel: gives the held stock back and unlocks the cart |
| `POST /v1/order/cash-quote`, `POST /v1/order/cash` `{quoteId}` | show the cash total, then confirm exactly that total |
| `POST /v1/order/payment` | hand off to the hosted payment page |

`POST` and `DELETE /v1/order` and both cash routes also take an `orderId`: the order the caller means. When it is not the cart's own, nothing is done and the answer is `order_closed` (that order is over without a confirmation: cancelled, its time ended, or nothing could be held) or `order_changed`.

## Pages
| Address | Shows |
|---|---|
| `/` | all items with their published price |
| `/product/<itemRef>` | one item, and the form that puts it in the cart or changes its number there |
| `/cart` | the cart's lines, each with its own form to change or remove it |
| `/checkout` | the next step of the browser's own cart: choose the delivery, see the total, confirm it, order placed; or why it cannot go on |
| `/checkout/earlier` | the order this browser confirmed before it started its present cart |

`POST /checkout/order`, `/total`, `/confirm`, `/cancel` and `/again` are the buttons of that page. Opened as an address they show the checkout.

Arabic from right to left, or English with `?lang=en`; every link and form keeps the language. Errors have pages of their own: no store here, cart expired, item or page not found, too many tries, store busy or not available, not enough left in stock, no delivery, no cash on delivery, store closed.

- **One place decides.** A page asks the HTTP surface with the browser's own host, `Origin`, cookie and address, and turns the answer into HTML. The store, limits, origin check, prices and refusals are the surface's. A page costs one read, two when the browser has a cart, so the visitor limit allows 60 to 120 pages a minute from one address.
- **Forms.** Plain HTML, no scripts. A form is read only when the surface reads it, inside its limits and its time. A change that worked answers with a redirect to the cart. A refused quantity stays on the page with what was typed and the reason at its field. When the line has left the cart in another tab, or its item is off sale, the page says that instead.
- **Figures.** Published prices only, written from the minor units. There is no sum of our own: the one total is the books side's figure, shown at the checkout before the order can be confirmed. A price that is not a whole number of minor units, or whose currency or unit has no text under `pages.currency` or `pages.per`, is never printed: the item is "not available for now", and the log says `price_unreadable`. The service does not sell it either (`src/price.mjs`, one rule for both): it cannot be added or raised, also not from a page that was open before or over `/v1` (`item_off_sale`), no order is placed with it, and no total is asked for. It can only be taken out of the cart. All four listed currencies have two decimals.
- **Names.** An item named in one language only shows that name on the other language's pages too, marked with its own language and direction. An item without any name is on no page and cannot be bought; the log names it.
- **Checkout.** One form chooses the delivery and holds the stock, and the total follows at once; the order counts only after "Confirm order", which carries the quote id. Sent again while that order is there, the same form leads to it. Sent again after a cancel (from an old page, by a reload or in a second tab), it places a new order and holds stock for what the cart holds at that moment. That confirms nothing: the new total comes first, and "Confirm order" of an old page does nothing to the new order. A confirmation that was still waiting when the shopper cancelled says that the order is closed. Only couriers that take cash are listed, because cash on delivery is the one way to pay shown: whether a shopper may pay online without a sign-in is an open founders' question. A cart with an item that is gone or "not available for now" is not ordered: the cart asks to remove it first. An order that waits, was held too long or cannot be paid in cash says so and can be tried again, started again or cancelled. Every button names the order its page is about. On a page that was open before it leads to that order when this browser confirmed it, says that it is closed and was not confirmed, or says that the page is out of date; it never acts on another order. The minutes left are those the service takes a confirmation for (`confirmBy`): 20 at most. In the last minute the page offers only to cancel. A store that cannot deliver says so in the cart, before the checkout. A checkout takes about six of the 30 changes a minute one address may make.
- **Person check.** The form passes on a field named `check`. No page shows a check yet, so with a real bot check port every order is refused until its widget is built in.
- **Log.** The surface logs its requests; the pages add their own refusals and failures, unreadable prices and refused colours. No entry holds an address, a cookie or anything the shopper wrote.
- **Look.** Tokens and fonts are the brand's own files (`docs/brand/tokens`, `web/app/public/fonts`), read at the start, so they must ship with the service; a browser gets the styles without their comments. A store's colours are its `branding.light` and `.dark`, made from `primaryColour` with `docs/brand/tools/derive_tenant_theme.py`. All names in `src/brand.mjs` must be there with plain colour values, and words and buttons must be readable in both themes (4.5 to 1 for words, 3 to 1 for the edge of a button); else the store gets the platform's look and the log says `colours_refused` at the start.

## Rules of the HTTP surface
- **Store.** The host name is looked up in the `hosts` of the store table. No parameter, header or body field can name a store or a tenant. A host two stores claim stops the service at the start.
- **Cart.** The id is random and lives only in the cookie `__Host-cart` (HttpOnly, Secure, SameSite=Lax). No route takes a cart id. An order id is only compared with the cart's own order: it opens nothing. A change is taken only with the `Origin` of the store's own page.
- **Figures.** A body may hold only the fields above; a price or a total in it is refused. The cash total is shown first and stands behind a `quoteId`; if the books side's figure has changed at the confirmation, nothing is confirmed.
- **Replay.** The same request again finds the same order. A confirmation is bound to one order through its quote.
- **Bot check.** Asked before a new order holds stock, and after the checks that cost nothing: an empty cart, no delivery chosen or no place for another order is refused without spending the shopper's token. Those checks run again when the order is saved. The port is `verify({ store, action, token }) -> { human: true }`; its adapter must also check that the token was made for this store and action and is used once. No answer, a fault or anything else refuses.
- **Outside `mode: 'local'`** (any other value, or none): one made-up port refuses every request. Online payment is refused with `payment_closed` (AP-PAY-01, below); delivery and cash on delivery are refused with `receiver_closed`, because nobody is asked yet for the name, phone and address ("Not built yet", item 5). So nobody could finish an order there, and every order is refused with `store_closed` before the person check: no stock is held. Rules for the day cash opens there are in the code already: the store sells in EGP, names an `eReceiptIssuer` and sets `codMaxMinor`; the cart has a delivery whose courier takes cash; the store has a place for another cash order; and a missing bot check refuses every order.
- **Limits** (`LIMITS` in `src/limits.mjs`, first guesses): requests per minute, reading and acting counted apart, and requests running at once, each per visitor, per store and in total. Half of the total is split evenly between the stores and no other store can take it. In all stores together a visitor gets twice the limit of one store, so nobody takes the shared half alone. The service does not start when the total is too small for that.
- **One visitor** is one IPv4 address or one IPv6 /64, kept only as a keyed hash. Shoppers behind one shared address share its limits. A visitor gets at most a quarter of a store's carts, holds and cash orders. At the cash limit, the visitor's or the store's, the answer is `cod_full`: contact the store.
- **Courier connections.** `/v1/delivery-options` and the cart show a courier's `connectionRef`, our own name for the store's connection, to the shopper. It opens nothing: a choice is taken only from the list of the store's own tenant. Ids that say nothing are owed with the list the shipping contract does not have yet (last row of the gaps below).
- **Waiting.** A port gets 10 seconds, a body and the bot check 5; then the request is refused and its place is free.
- **Log.** Store, route, code, status and order id, and for the catalogue the items left out because they have no name (how many, and the first five ids); never the cart id or an address.

## Rules it keeps
- Carts never call out. Stock is held only when an order is placed (record ownership E4a), for 30 minutes.
- One idempotency key per order. A lost reply is looked up with that key; anything unclear stays pending, including a reply with another key or operation.
- The hold ends at the books side's time if that is earlier than the 30 minutes asked for.
- Once a checkout is requested, the cart is never reset or removed: after the hold ends it answers `payment_unknown`.
- Per store: `maxUnitsPerCart` (default 20), `maxOpenHolds` (default 20), `maxCarts` (default 1000). Carts expire after 2 hours unless they have a live hold or a checkout. A full store drops one cart to make room: the oldest of the visitor who has the most, never one with an order or with an order being placed.
- Delivery options come from the tenant's courier connections only. Shipping contract 0.2.0 covers Egypt and EGP; any other country or store currency is refused. A `live` connection without a passed sandbox check is left out. The choice is checked again before payment.
- A store that ships (EGP) takes no order without a delivery choice, unless `deliveryOptional` is set (shoppers may collect). Sandbox connections are offered only with `allowSandboxCouriers`. The books side gets the choice and the payment method, and returns the amount due, delivery included.
- Cash on delivery needs at least 10 minutes of the hold left (so a shopper has 20 to confirm), a courier that supports it and a store `codMaxMinor` (the most it collects, in minor units; off when unset). The courier's support is checked again at confirmation.
- An order is paid online or in cash, never both.
- Cancelling uses `release_stock` with one key per cancellation. Until the answer is clear the order stays closed. An order with a checkout or a confirmed cash order cannot be cancelled here.
- While an order waits for the bot check or the courier list, the cart is locked and a cancellation answers `order_pending`: ask again.
- A courier that is gone is found before stock is held, and the shopper chooses again. After that, cancelling the order opens the choice.
- A confirmed cash order keeps its cart. Per store: `maxCodOrders` (default 20); at the limit, online payment stays open in local mode.
- The payment session ends before the stock hold does. The redirect must be https, default port, on the store's allow-listed host.

## Test
```
node --test web/storefront/src/*.test.mjs
```
CI runs it in `.github/workflows/web.yml`. To try it by hand, start the server and open `http://demo-trading.localhost:8787/` or `http://demo-gifts.localhost:8787/` in a browser:
```
STOREFRONT_MODE=local node web/storefront/src/server.mjs
```
Without `STOREFRONT_MODE=local` the server counts as production and refuses every page and every route, because its ports are made up; only the styles and fonts load.

The routes under `/v1` answer beside the pages:
```
curl "http://demo-trading.localhost:8787/v1/catalogue?lang=en"
```
A change also needs `-H 'origin: http://demo-trading.localhost:8787'`, and the cookie of `POST /v1/cart` sent back with `-H 'cookie: ...'`.

## Not built yet (WEB-046 stays open)
1. Pages: the person check's widget, `/pay/return/<id>`, pictures of the items, the store's logo, a short order number (it is the order's id now), which item is short when stock runs out (the contract's answer does not say), and the link from the [public pages](../public/README.md) store route.
2. Payment status. The payments contract has `payment.*` events (section 6) but no operation that reads a payment. Until the service takes them, a cart with a checkout stays locked after its hold ends, even if it was never paid or the payments service never got the request, and counts toward `maxCarts` for good. If the first checkout call is lost, a retry more than a minute later is always refused, and until the hold ends the order can be neither paid, cancelled nor confirmed for cash.
3. Durable storage and an outbox for carts and orders (state is in memory: a restart forgets every cart, order and key).
4. Full schema validation of what the ports return.
5. Who receives the order, and where: name, phone and address (`consigneeRef`, `deliveryAddressRef` in the shipping contract). A cash order cannot be shipped without them. They are personal data, so this needs storage (3) first. Until then only local mode takes a cash order.
6. A confirmed cash order leaves this service only by hand-off (first contract gap below). Until then it counts toward `maxCodOrders` for good.
7. Before a public host: a real bot check adapter; a flood rule in front of this service, which must stand first. It is owed and has no owner: no design and no plan row covers this service (WEB-055 is for the public pages), see Q-1002 in the [open questions](../../docs/open-questions.md). Without it a few addresses can fill one store's minute, and many addresses with few carts each can fill the store and push out the carts of real shoppers. Shoppers behind one shared address lose theirs first, because in a full store the address with the most carts gives up its oldest, and once that address has its quarter no new cart starts behind it; a limit per item (one visitor's holds can still take all stock of an item with little of it, for 30 minutes at a time; this needs a stock figure or a store setting); limits counted in one shared store when more than one process runs; the visitor's address from the host's own trusted header; limits measured; `LIMITS` and the `hosts` table from checked configuration.
8. Egypt: stays closed until its e-receipt issuer is named (ADR-0076 item 10).
9. Creating the shipment, label and tracking. The contract needs a signed-in human for a cash on delivery shipment (section 3), so this belongs to the merchant's side after order hand-off (WEB-049).

## Contract gaps to settle before real use
None of these is changed here. Each needs a contract version and an ADR.

| Gap | Contract | Recommendation |
|---|---|---|
| **Create order.** No operation creates the sales order or hands it off (record ownership S6). The checkout links the storefront's own order id as `sales_order` | business operations | New write `create_sales_order`, natural key `caller.service` + `orderRef`; input: `orderRef`, `reservationId`, the lines, the delivery choice, the payment method; no price and no total in it. Caller `storefront` as `system` |
| **Amount due.** No operation returns it; the `figures` port is a placeholder | business operations | New read `quote_order` (lines, delivery, payment method): amount due, currency, tax included, valid until. `create_sales_order` names the quote and refuses with a code of its own when the figure has changed |
| **Extend hold.** No operation extends or converts a hold. A confirmed cash order's hold still ends after 30 minutes, so its stock can be sold again before hand-off | business operations | `create_sales_order` takes the hold over in its own transaction. No separate extend operation |
| **Anonymous shopper.** AP-PAY-01 expects a human tenant user to submit a checkout, and shoppers call the books side as `system` | action policy, payments | A row for a shopper's own order: only the figure `quote_order` gave, only the hosted page, a limit per store, no approver. A service account per tenant that may call only the storefront's own operations. Partner's agreement and a security review |
| **Read a payment.** See item 2 above | payments | A read by our own checkout key: state, or "never received". Events stay the normal way |
| **Delivery.** No shipping operation lists a tenant's connections or quotes a charge | shipping | A list for the storefront without key references; the charge goes into `quote_order` |
