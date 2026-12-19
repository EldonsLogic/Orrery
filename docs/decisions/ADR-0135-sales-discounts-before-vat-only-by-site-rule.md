# ADR-0135: Sales document discounts come off the amount before VAT only, by a stored site rule

Status: Proposed
Owner: partner
Approved by: pending. The partner chose the outcome (2026-12-19, "6. A": allow only before-VAT discounts for now). The method below differs from the one on that card, so it needs the partner's confirmation, a security review (RULES 42) and Eldon's line-by-line review (Tier 3)

Plan ID: ERP-030.

## Context
The engine's default takes a document discount off the total including VAT. Net plus VAT then misses the total by 0.01 on about one in four such invoices in our test (59 of 248), and our print and e-invoice checks refuse them after posting. Discounts before VAT: 0 of 303 (PR #860).

The card proposed to remove the option "Grand Total" from the field. Tried on the real engine, that is not safe on a site with documents. The engine writes its default on every document, with or without a discount, and checks it on every save. With the option gone it refused credit notes, the saving of old drafts, and invoices from old orders, even where no discount was ever given. It also let the discount through during a data import.

## Decision
- Applies to quotations, sales orders, delivery notes and sales invoices.
- The default becomes "Net Total" through one property setting per document type. The old option stays.
- The database column's own default is changed with it, by one table statement per document type, only when it differs. Otherwise the engine alters that column the next time a field is added, and our check on table changes refuses every new field on these four types.
- One stored site rule per document type refuses saving a document whose discount is not zero and is taken off the total including VAT. It uses the runtime policies that already exist. No new enforcement code and no tax, discount or rounding arithmetic.
- Exception: a credit note or goods return made against an existing document, because it repeats the discount that document was posted with. Only delivery notes and sales invoices have this exception.
- Provisioning sets both, and stops if it cannot. A second run writes only what is missing or different, and puts a switched-off rule back. The table statements run first, because each one commits.
- For the security review: the table statement is a direct change during provisioning, outside the guarded change path and its gate. It sets only a default, no data or type. Because it commits, the settings provisioning wrote before it are saved at that point, not at the end.
- Sites that already exist get it from a migration patch, as for the event outbox (ERP-009).

## Consequences
- An old draft, or an invoice made from an old order, that carries such a discount must be changed to a discount before VAT. The amounts change when that is done.
- A percentage given without naming the basis is now taken off the net amount.
- The engine's cash discount works only on the total, so it is refused too.
- The rule cannot read the original of a credit note. A user can still put a discount on the total on a credit note whose original had none. The print check remains the guard there.
- A site administrator role (System Manager, Finance Director, Operations Director) can switch the rule off; that is audited.
- Through the gateway the user sees the general "invalid input" answer without the reason. The stored text in English and Arabic waits for a channel and for the native review.
- Pricing rules, subscriptions and point-of-sale profiles that put a discount on the total produce invoices that are refused. Point-of-sale invoices themselves are not covered.

## Alternatives rejected
- Removing the option: see Context.
- A built-in (Tier 0) guard: no site could switch it off, but it is code in the enforcer. It can replace the stored rule later.
- Our own rounding or a printed rounding row: code in the tax path, or an open question on the official e-invoice rule.

## Supersedes
none.
