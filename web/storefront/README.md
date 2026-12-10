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
- One idempotency key per order. A lost reply is looked up with that key; anything unclear stays pending.
- The payment session ends before the stock hold does. The redirect must be https, default port, on the store's allow-listed host.

## Test
```
node --test web/storefront/src/*.test.mjs
```
CI does not run this yet: `.github/workflows/web.yml` needs that line.

## Not built yet (WEB-046 stays open)
1. Cash on delivery, and shipping through the [shipping contract](../../contracts/shipping-connector.md).
2. HTTP surface and pages, with rate limits: an anonymous shopper can otherwise hold all stock. Link to the [public pages](../public/README.md) store route.
3. Durable storage and an outbox for carts and orders (state is in memory).
4. Full schema validation of what the ports return.
5. Releasing a hold on cancel, and reading payment status: until then a paid cart whose hold lapses could be ordered and paid again.
6. Egypt: stays closed until its e-receipt issuer is named (ADR-0076 item 10).

## Contract gaps to settle before real use
- No operation creates the engine sales order or hands the order off (needs a contract version and an ADR, record ownership S6). The checkout links the storefront's own order id as `sales_order`.
- No operation returns the amount due for an order.
- Action-policy row AP-PAY-01 expects a human tenant user to submit a checkout; an anonymous shopper is not covered.
