# Semantic layer for metrics (OPR-006)

Status: draft
Owner: eldon

Spec: [04-operate](../specs/04-operate.md) item 3. Code: `services/operate/metrics/`. Principle 6: numbers come from code, words come from the model.

## 1. What a metric is
A metric is a platform-registry entry (default, Q-669), never model output:
| Field | Meaning |
|---|---|
| `id` | Stable dotted id, `<domain>.<name>` (`sales.revenue`). An id never changes meaning; a new meaning is a new id. |
| `label_key` | i18n key with Arabic and English text (`metrics.sales.revenue`). No hard-coded strings. |
| `sources` | Event types read ([events](../../contracts/events.md)) or, later, a named engine report. A formula reads nothing else. |
| `formula` | Deterministic code. Exact `Decimal` sums, no floats, rounding once at the end. |
| `grain` | `month` (param `period=YYYY-MM`) or `as_of` (param `as_of=YYYY-MM-DD`). Calendar days, compared with the booking date of a document or payment ([ADR-0172](../decisions/ADR-0172-a-figure-counts-by-the-booking-date.md)); the company's time zone decides only what "today" is. |
| `dimensions` | Declared optional filters (`customer_id`, `branch_id`), an exact match on the event's `data` field, one value each, 1 to 64 characters of `A-Za-z0-9._:-`. A document without the field is excluded when the filter is set. A bad value or an undeclared param is refused (`MET-003`). Group-by is a follow-up. |
| `roles` | Any-of roles that may read it. The check uses the caller's verified roles only. |
| `records` | The record types of the company's setup that the figure counts (`sales_invoice`, `credit_note`, `payment`). A role needs `read` on each of them. A metric without this entry gives no figure. |
| `unit` | `money` (carries a currency) or `count`. |

## 2. Money and rounding
Amounts are decimal strings in events (at most 18 integer and 6 fraction digits). A request names one currency; an event in another currency refuses (no conversion in v0). The result is rounded half-up to the currency's minor units (SAR, AED, EGP, QAR: 2). Credit notes subtract from invoices. An unknown currency refuses.

## 3. How the chat uses it
The model sees `catalog(principal)`: ids, label keys, units and grains the caller may read. It asks for `get(principal, metric_id, params)` by id. The result is a typed object (`value`, `currency`, `watermark`, `event_count`). The model may explain it in words; it never computes, adjusts or re-rounds a number, and a number it writes that is not in a result is a defect. The UI renders the value from the result, not from model text: in the chat, code writes a line with the name, the period, the currency and the value of each figure (`metrics/words.py`, ADR-0168 item 7).

## 4. Permissions and tenancy
Permission is checked before any data is read, and again on every cache hit. Every way that shows figures (a report run or saved from the chat, the report and department routes, `metric.query`) first asks `services/operate/metrics/rights.py` with the live setup: a role gives a right to a figure only if it covers the whole company, is named by the metric and may read every record type the figure counts, all in one role; a field hidden from any role of the person, in a record or in its rows to any depth, stops all figures (ADR-0126 item 17, ADR-0168). `MetricService` does not read the setup itself: it gives a person whose setup nobody asked no figure (empty catalog, `MET-001`), so a new way that forgets to ask shows nothing. Eldon, 2026-11-26: sales_rep gets no company-wide metrics; own-sales figures are a follow-up. The tenant comes from the verified principal. The event loader is not trusted: one event with a different `tenant_id` refuses the whole call. Duplicate `event_id`s count once (delivery is at-least-once). An event's `occurred_at` plays no part in a figure.

## 5. Caching
Per tenant, keyed by metric id and canonical params, valid while the highest event `sequence` is unchanged; any new event recomputes. Caches never cross tenants. A request that asks for several figures from one load reads each date once and computes each distinct uncached figure once; both stay with that request (OPR-046). A shared cache and a TTL come with the platform cache (Q-562); its key must hold the counting rule (ADR-0172).

## 6. Refusal codes
`MET-001` unknown metric; `MET-002` permission denied; `MET-003` invalid params; `MET-004` tenant mismatch; `MET-005` currency mismatch; `MET-006` bad event data (malformed amount; a document or payment without a readable `posting_date`, in whatever month it was written; an event without an `event_id`; a `document.issued` event in the window whose `document_type` is missing or is anything but `invoice` or `credit_note`; a negative `total`; a missing, malformed or larger-than-total `tax_total` on net revenue; a credit note in the window whose filtered `customer_id` or `branch_id` is missing or not a valid id); `MET-007` no verified principal. Messages carry no data; customer text comes from the catalog by code. Every refusal fails closed.

## 7. v0 metrics
`sales.revenue` (tax-inclusive, as issued, unchanged), `sales.revenue_net` (slice 4: `total` minus `tax_total`, credit notes subtract; a missing, malformed or larger-than-total `tax_total` refuses with `MET-006`), AVAILABILITY TRAP: one legacy invoice without `tax_total` makes `sales.revenue_net` refuse (`MET-006`) for the whole period, so keep it out of the chat allow-list until the emitter carries `tax_total` (Q-670). With a customer or branch filter, an invoice without that field is excluded, but a credit note without it refuses (`MET-006`), so the emitter must copy `customer_id` and `branch_id` onto credit notes; filter values are exact strings matched in full (a trailing newline is not ignored): an invoice with a different id is excluded, while a credit note with a malformed id (missing, null, empty, not a string or a bad pattern) refuses. An unattributed invoice is still excluded silently, which can make filtered revenue negative, so the emitter must also carry `customer_id` and `branch_id` on every invoice (Q-670). `sales.order_count` ignores credit notes, so it never refuses on one; `finance.receivables_outstanding` (no dimensions: payments carry no customer or branch; invoices minus credit notes minus payments, up to the end of the day). Ids match the `metric` enum of `metric.query` in contracts/tool-api.md where one exists; `sales.order_count` counts issued invoices here. `finance.receivables_outstanding` has no listed id (the contract lists `finance.receivables_aging`, a different shape), so it stays and the contract list needs it added (OPR-006 slice 2).

## 8. Assumptions and follow-ups
- Fixtures assume `document.issued` data carries `document_type`, `total`, `currency`, `posting_date`, and `payment.created` carries `invoice_id`, `amount`, `currency`, `posting_date`. Slice 4 adds the optional `tax_total`, `customer_id` and `branch_id` on `document.issued`. The record-event schema carries only `posting_date` of these (Event stream 0.10.0), and no writer sends any of them yet (Q-670).
- Definitions live in a platform registry in code (Q-669; proposal below).
- Slice 4 done: dimension filters (customer, branch) on revenue, net revenue and order count; tax-inclusive `sales.revenue` kept, tax-exclusive `sales.revenue_net` added.
- PROPOSALS for Eldon (safe defaults, not decisions): Q-669 option (c), platform registry in code with the Blueprint only selecting and parameterising platform metrics, so a metric id never changes meaning; Q-670 emitter adds the fields additively (`tax_total`, `customer_id`, `branch_id` with the others), no engine-report reads in v0. Partner lane (ERP-009) must agree.
- Follow-ups: group-by slices, customer filter on receivables (needs the invoice's customer joined to payments), engine-report sources, a cancelled document, which stays in every figure until the writer reports it (Q-670) and the metrics take it off in the month of its reversal (OPR-047), shared cache, ar/en catalog strings, wiring into the agent runtime allow-list, report builder (OPR-008), the spec 04 test that the model never outputs an unverified number, a `contracts/tool-api.md` entry for `sales.revenue_net` and the filter params.
