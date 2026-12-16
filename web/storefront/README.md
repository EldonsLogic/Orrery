# web/storefront

Status: first slice on fixtures and fakes (WEB-046), not deployed, no HTTP surface
Owner: eldon

The storefront service ([ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md) items 21 and 24): catalogue, cart, stock hold and hosted-checkout handoff. It creates orders only. Order totals, tax, invoices and e-invoicing come from the books side; payment status comes from the payments service.

## Parts
- `src/service.mjs`: the service. Three injected ports: stock ([business operations](../../contracts/business-operations.md)), order figures, and payments ([payments connector](../../contracts/connector-payments.md)).
- `src/fakes.mjs`: in-memory ports for tests. The order-figures port has no contract yet; its shape is a placeholder.
- `fixtures/stores.json`: two synthetic stores. The tenant comes from this configuration, never from the caller.
- `messages/{ar,en}.json`: text for every refusal code.

## Rules it keeps
- Carts never call out. Stock is held only when an order is placed (record ownership E4a), for 30 minutes.
- One idempotency key per order. A lost reply is looked up with that key; anything unclear stays pending, including a reply with another key or operation.
- The hold ends at the books side's time if that is earlier than the 30 minutes asked for.
- Once a checkout is requested, the cart is never reset or removed: after the hold ends it answers `payment_unknown`.
- Per store: `maxUnitsPerCart` (default 20), `maxOpenHolds` (default 20), `maxCarts` (default 1000). Carts expire after 2 hours unless they have a live hold or a checkout.
- The payment session ends before the stock hold does. The redirect must be https, default port, on the store's allow-listed host.

## Test
```
node --test web/storefront/src/*.test.mjs
```
CI runs it in `.github/workflows/web.yml`.

## Not built yet (WEB-046 stays open)
1. Cash on delivery, and shipping through the [shipping contract](../../contracts/shipping-connector.md).
2. HTTP surface and pages. Before it is exposed: rate limits per client and per store, and a bot check at `placeOrder`. The caps above bound stock and memory, but one client can still use them all up and block other shoppers. Link to the [public pages](../public/README.md) store route.
3. Durable storage and an outbox for carts and orders (state is in memory).
4. Full schema validation of what the ports return.
5. Releasing a hold on cancel, and reading payment status (needed before a real payments connector): until then a cart with a checkout stays locked after its hold ends, even if it was never paid, and counts toward `maxCarts` for good.
6. Egypt: stays closed until its e-receipt issuer is named (ADR-0076 item 10).

## Contract gaps to settle before real use
- No operation creates the engine sales order or hands the order off (needs a contract version and an ADR, record ownership S6). The checkout links the storefront's own order id as `sales_order`.
- No operation returns the amount due for an order.
- Action-policy row AP-PAY-01 expects a human tenant user to submit a checkout; an anonymous shopper is not covered.
- Anonymous shoppers call as `system`. This needs an ADR before WEB-049: a service account per tenant, allowed only `reserve_stock` and `get_outcome`.
