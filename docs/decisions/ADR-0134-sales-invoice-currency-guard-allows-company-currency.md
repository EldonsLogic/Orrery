# ADR-0134: The sales invoice currency guard allows an ordinary company-currency invoice

Status: Proposed
Owner: partner
Approved by: pending. The partner chose to fix the fault now, with a security review (2026-12-19, "1. A"); this text still needs both founders, and Eldon's line-by-line review (Tier 3)

## Context
The Tier 0 currency guard treated every value on a new sales invoice as a change. A user with only the Accounts User role could therefore create no sales invoice at all, not even in the company's own currency.

## Decision
- Without Accounts Manager, Finance Director or System Manager, a user may create a sales invoice only if its currency and its receivable account's currency equal the company's currency, and the rate is exactly 1.
- The company's currency is read from the Company record in the database, not from the invoice, because a request can set the invoice's cached value.
- On a new invoice, any other value, or one that cannot be read, is refused.
- On an existing invoice, a change of rate or of receivable account currency is refused. So is a change of currency or company that leaves the invoice outside the company's currency.
- An existing invoice whose rate, currencies and company are unchanged is not refused by this guard. Such a user can therefore still save and submit a foreign-currency draft that a manager prepared. This was already so before this decision.

## Consequences
- Site policies and the condition grammar do not change.
- The condition text shown for this guard describes existing invoices only; the rest is in code (`guarded_apply/policy_enforcer.py`).
- Nothing stored needs migrating: Tier 0 guards are never stored.

## Alternatives rejected
- Giving finance users the Accounts Manager role: too much access.
- Skipping the guard on new invoices: it would let any rate through.
- Changing what "field changed" means: it would alter every site policy.
