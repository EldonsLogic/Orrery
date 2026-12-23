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

## Note 2026-12-19: existing sites, and four points from Eldon's review of PR #869
The decision above does not change.
- Existing sites: the later change named in the decision is the migration patch `erp_030_net_total_discount`. It also runs when our app is installed, so sites made by the provisioning script have the rule from the start. A failure stops the migration, also when it is told to skip failing patches, and the patch stays pending. The column defaults may then already be changed: every new field on the four types is refused until a later migration succeeds. In a migration over all sites, the sites after the failed one are not migrated, also with `--skip-failing` (from the engine's source).
- A failure during the installation of our app is different. The engine lists the app as installed and the patch as done before it runs our app's after-install step. A second installation or a migration alone then succeeds without the rule and reports nothing. The error therefore names the repair: delete and create again a site that was just being made; on any other site correct the cause, run `bench --site <site> run-patch --force change_engine.patches.erp_030_net_total_discount`, then `bench --site <site> migrate`.
- The limit on credit notes is wider than stated above. The original may also have had a discount before VAT: its credit note can be switched to a discount on the total. The print check remains the guard.
- A credit note made from a goods return names no original invoice, so the rule refuses it when the old delivery note had a discount on the total. If the return is told to issue its credit note itself, the whole return is refused. The rule cannot tell this credit note from a free-standing one with a new discount, so it is refused for now. Whether to allow it is an open question to the founders (Q-931 in [open-questions.md](../open-questions.md)), not a decision of this note. What works: post the return without that option, then make the credit note from the invoice.
- Amending an old document with a discount on the total is refused until the discount is changed to before VAT. Cancelling it is not affected.
- Auto Repeat of such a document is refused too. As shipped, the engine allows Auto Repeat on quotations, sales orders and delivery notes; only for invoices must a site switch it on. With an outgoing mail account the engine logs the refusal and switches that repeat off. Without one, its notice by e-mail fails and the whole run of that day is undone, the other repeats of that run included (seen on the bench with the engine's job runner). The engine makes a document only when the repeat's next date is today, so every repeat that was due in that run, also one without a discount, keeps a past date and makes no more documents, while it still shows as active. Saving the repeat again gives it a new date.
- Before migrating a site, its operator lists the active repeats on the four types whose source document has a discount (amount or percentage) on another basis than "Net Total", and changes or stops them.
- A missing document table now stops the setup before anything is written, so our app no longer installs on a site without the accounting app, or before it. One test did that: the prefix-twin site of the tenant isolation suite (SEC-004) had our app only. It now has the accounting app too. No other script, workflow, test or runbook in the repo installs our app without it. The development script still accepts such a list in its `--apps` option and then stops with this error, on purpose.

## Alternatives rejected
- Removing the option: see Context.
- A built-in (Tier 0) guard: no site could switch it off, but it is code in the enforcer. It can replace the stored rule later.
- Our own rounding or a printed rounding row: code in the tax path, or an open question on the official e-invoice rule.

## Supersedes
none.
