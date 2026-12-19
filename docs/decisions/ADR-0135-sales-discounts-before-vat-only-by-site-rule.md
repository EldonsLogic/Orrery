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
- One stored site rule per document type refuses saving a document that has a discount, as an amount or a percentage, on any other basis than exactly "Net Total". The engine treats every other value as "including VAT" and trims spaces only after the rule has run, so a rule that names "Grand Total" would be passed by "Grand Total " with a space. A document without a discount is not refused, whatever its basis. It uses the runtime policies that already exist. No new enforcement code and no tax, discount or rounding arithmetic.
- Exception: a credit note or goods return made against an existing document, because it repeats the discount that document was posted with. Only delivery notes and sales invoices have this exception, and only for the exact old value "Grand Total".
- Provisioning a new site sets both, and stops if it cannot. The step itself can run again: it writes only what is missing or different, and puts a switched-off rule back. But the adapter does not provision a site it has already recorded, so on a running site a switched-off rule stays off until a role that may change it switches it on again, or the step is run by a later change.
- The table statements run first, because each one commits. If provisioning fails between them and the property settings, the check on table changes refuses every new field on the four types until provisioning succeeds.
- For the security review: the table statement is a direct change during provisioning, outside the guarded change path and its gate. It sets only a default, no data or type. Because it commits, the settings provisioning wrote before it are saved at that point, not at the end.
- This change reaches only sites that the adapter provisions from now on. Sites that already exist, and sites made by the provisioning script, do not have the rule until a separate later change brings it to them with a migration patch, as for the event outbox (ERP-009).

## Consequences
- An old draft, or an invoice made from an old order, that carries such a discount must be changed to a discount before VAT. The amounts change when that is done.
- A percentage given without naming the basis is now taken off the net amount.
- The engine's cash discount is refused on the total including VAT. With "Net Total" it saves and is calculated as an ordinary discount before VAT; if the invoice names a discount account while the engine's discount accounting is off, the engine itself refuses to post it.
- The rule cannot read the original of a credit note. A user can still put a discount on the total on a credit note whose original had none. The print check remains the guard there.
- A credit note repeats the discount of its original when the stored basis is exactly "Net Total" or "Grand Total". Two kinds of older invoice differ: one with a percentage and no basis (nothing was taken off, 114.99), and one saved with a padded "Net Total" (calculated on the total, 104.98). The engine calculates the credit note of both before VAT (103.49), so it does not match. This change neither causes nor corrects that.
- A site administrator role (System Manager, Finance Director, Operations Director) can switch the rule off; that is audited.
- Through the gateway the user sees the general "invalid input" answer without the reason. The stored text in English and Arabic waits for a channel and for the native review.
- Pricing rules, subscriptions and point-of-sale profiles that put a discount on the total produce invoices that are refused. Point-of-sale invoices themselves are not covered.

## Alternatives rejected
- Removing the option: see Context.
- A built-in (Tier 0) guard: no site could switch it off, but it is code in the enforcer. It can replace the stored rule later.
- Our own rounding or a printed rounding row: code in the tax path, or an open question on the official e-invoice rule.

## Supersedes
none.
