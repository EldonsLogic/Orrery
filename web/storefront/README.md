# web/storefront

Status: two slices on fixtures and fakes (WEB-046), not deployed, no HTTP surface
Owner: eldon

The storefront service ([ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md) items 21 and 24): catalogue, cart, delivery choice, stock hold, hosted-checkout handoff and cash on delivery. It creates orders only. Order totals, tax, invoices and e-invoicing come from the books side; payment status comes from the payments service.

## Parts
- `src/service.mjs`: the service. Four injected ports: stock ([business operations](../../contracts/business-operations.md)), order figures, payments ([payments connector](../../contracts/connector-payments.md)) and shipping ([shipping connector](../../contracts/shipping-connector.md)).
- `src/fakes.mjs`: in-memory ports for tests. The order-figures port has no contract yet, and the shipping contract has no operation that lists a tenant's connections; both port shapes are placeholders.
- `fixtures/shipping.json`: synthetic courier connections (`capability` objects).
- `fixtures/stores.json`: two synthetic stores. The tenant comes from this configuration, never from the caller.
- `messages/{ar,en}.json`: text for every refusal code.

## Rules it keeps
- Carts never call out. Stock is held only when an order is placed (record ownership E4a), for 30 minutes.
- One idempotency key per order. A lost reply is looked up with that key; anything unclear stays pending, including a reply with another key or operation.
- The hold ends at the books side's time if that is earlier than the 30 minutes asked for.
- Once a checkout is requested, the cart is never reset or removed: after the hold ends it answers `payment_unknown`.
- Per store: `maxUnitsPerCart` (default 20), `maxOpenHolds` (default 20), `maxCarts` (default 1000). Carts expire after 2 hours unless they have a live hold or a checkout.
- Delivery options come from the tenant's courier connections only. Shipping contract 0.2.0 covers Egypt and EGP; any other country or store currency is refused. A `live` connection without a passed sandbox check is left out. The choice is checked again before payment.
- A store that ships (EGP) takes no order without a delivery choice, unless `deliveryOptional` is set (shoppers may collect). Sandbox connections are offered only with `allowSandboxCouriers`. The books side gets the choice and the payment method, and returns the amount due, delivery included.
- Cash on delivery needs at least 10 minutes of the hold left, a courier that supports it and a store `codMaxMinor` (the most it collects, in minor units; off when unset). The courier's support is checked again at confirmation.
- An order is paid online or in cash, never both.
- A confirmed cash order keeps its cart. Per store: `maxCodOrders` (default 20); at the limit, online payment stays open.
- The payment session ends before the stock hold does. The redirect must be https, default port, on the store's allow-listed host.

## Test
```
node --test web/storefront/src/*.test.mjs
```
CI runs it in `.github/workflows/web.yml`.

## Not built yet (WEB-046 stays open)
1. Creating the shipment, label and tracking. The contract needs a signed-in human for a cash on delivery shipment (section 3), so this belongs to the merchant's side after order hand-off (WEB-049).
2. HTTP surface and pages. Before it is exposed: rate limits per client and per store, and a bot check at `placeOrder`; `deliveryOptions` and `chooseDelivery` call the shipping port, so they need the limit too. The caps above bound stock and memory, but one client can still use them all up and block other shoppers. Link to the [public pages](../public/README.md) store route.
3. Durable storage and an outbox for carts and orders (state is in memory).
4. Full schema validation of what the ports return.
5. Releasing a hold on cancel, and reading payment status (needed before a real payments connector): until then a cart with a checkout stays locked after its hold ends, even if it was never paid, and counts toward `maxCarts` for good. A confirmed cash order is never released either: after `maxCodOrders` of them, cash on delivery answers `store_busy`, and one client can use them all up.
6. Egypt: stays closed until its e-receipt issuer is named (ADR-0076 item 10).
7. A cash order's stock stays held only until the 30 minutes end: this blocks real shoppers (see the gaps below).

## Contract gaps to settle before real use
- No operation creates the engine sales order or hands the order off (needs a contract version and an ADR, record ownership S6). The checkout links the storefront's own order id as `sales_order`.
- No operation returns the amount due for an order.
- No operation extends or converts a stock hold. A confirmed cash order's hold still ends after 30 minutes, so the stock can be sold again before the order is handed off.
- No shipping operation quotes a delivery charge.
- Action-policy row AP-PAY-01 expects a human tenant user to submit a checkout; an anonymous shopper is not covered.
- Anonymous shoppers call as `system`. This needs an ADR before WEB-049: a service account per tenant, allowed only `reserve_stock` and `get_outcome`.
