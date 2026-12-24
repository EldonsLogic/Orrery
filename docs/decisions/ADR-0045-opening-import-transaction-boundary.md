# ADR-0045: Opening import identity and transaction boundary

Status: Proposed
Owner: partner
Approved by: pending; Tier 3 cross-model, security and Eldon line-by-line review

## Context

ERP-013 consumes read-only DSC-011 rows and DSC-019 quarantine reports. Opening
balances fall inside [ADR-0031](ADR-0031-rigid-zone-code-authorship.md). Existing
adapter operations include independent commits and configuration changes; wrapping
those operations in a new journal cannot establish atomic financial imports.
[ADR-0027](ADR-0027-human-floor-action-policy-and-agent-authority.md) and
[ADR-0028](ADR-0028-recoverable-journaled-change-apply.md) remain Proposed; this
implementation does not accept or broaden them.

## Decision

Keep validation/preview pure and inject a server-owned `ImportBackend` into the
importer. Never expose role or backend selection in input. Apply authenticates a
human for the exact tenant/company, checks the approved hash, and writes records
and a unique tenant/batch journal in one backend transaction. All financial sums
use bounded exact Decimal arithmetic, and no source value is changed. Stock
follows the Q-551 answer (option a): the stated line value at currency precision
is authoritative and is compared and summed exactly, never recomputed from a
quantity and a rate; the importer refuses a line value that is not at currency
precision (more decimal places than the currency allows, trailing zeroes
included: `IMP-PRECISION`). The unit rate is derived from the stated line value
at the engine's rate precision when posting is built, so totals reconcile
exactly. Stock comparison sums the stated line values exactly, with no rounding
(Q-551); a unit rate is only derived from them, half up (ADR-0033). A check
(`derived_rate`) runs on every stock row at preview and again at apply, at nine
price decimals (UNVERIFIED until the bench run); it refuses a rate whose booked
value (quantity times rate, half up at currency precision) does not give the
stated line value back (`IMP-PRECISION`). The market
accountant confirms this rule before live use, and the engine's own rounding
stays UNVERIFIED until the bench run. Canonical approval includes source
report, context, rows and precision. The complete DSC-019 report is mandatory;
quarantine and unresolved owner review block every write.

The delivered SQLite backend is explicitly an offline reference implementation,
using the adapter's durable-store pattern. It proves local transaction rollback,
restart idempotency and competing-writer exclusion. It does not create native
ledger postings or imply live engine transaction guarantees. No public endpoint,
role grant, schema contract or provisioning behavior is changed.

## Alternatives rejected

- Separate journal and business databases: crash between commits can double-post.
- Replay existing independently committing configuration operations: cannot roll
  back the complete batch.
- Adopt only accepted rows or duplicate suggestions: silently alters the source.
- Implicit simulated fallback: conceals an unavailable runtime.

## Consequences

ERP-013's implementation PR is Tier 3. Cross-model/security and Eldon's human
line-by-line review remain mandatory. Production wiring must supply and verify a
native transactional writer, live account/link permission checks, reconciled
stock/subledger/control posting and the approval lifecycle before customer use.
The reference tests are synthetic regressions, not official conformance vectors.
Arabic strings remain explicitly unreviewed pending ADR-0033 review.

## Supersedes

None.
