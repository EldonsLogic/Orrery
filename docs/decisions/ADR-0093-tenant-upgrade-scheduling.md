# ADR-0093: Tenant upgrade scheduling moves tenants to a published country pack version in audited cohort windows, holds itself on any doubt, and rolls back to explicit final states

Status: Proposed
Owner: eldon
Approved by: pending (Sam's security review and Eldon's line-by-line; RULES 42)

## Context
ADR-0071 section 3.2 says a schedule "names a country, a target version and tenant cohorts, canary first" and that the registry calls `check_upgrade` for each tenant. It does not say who may create, hold, release, roll back or advance a schedule, when a schedule stops itself, how many may be open, or how a roll-back ends. PR #503 (CMP-053, `services/control-plane/packupgrade/`) builds that state machine with fakes. Sam's review of #503 (Medium 2) found these rules have no ADR, and RULES 42 requires one for compliance and tenancy changes. The package README and docstrings first cited "assumption 14" of the country pack store contract; that text is CMP-047's `check_upgrade` rule (PR #490) and covers the pin side only.

This ADR records the design as built at the head of #503 after Sam's and Eldon's rounds, plus the two policy stances Eldon decided on 2026-12-04. It changes no contract and no code. Real ports (UpgradeStore, AuditStore, StepUpVerifier, PinMover) come with CMP-054 and CMP-047 and are UNVERIFIED until built.

## Decision

### 1. Roles
- **Create:** a founder or the market's accountant. The schedule needs the market accountant's boundary approval (Q-657): a step-up the identity service verified as the signer's own (`StepUpVerifier`), else `PU-011`. A founder cannot sign for the accountant.
- **Advance:** the scheduler service or a founder. Cohorts are read from registry rows, never from the caller.
- **Hold:** a founder or the market accountant, with a step-up under 300 s old and a reason. Works from `scheduled` and `rolling_back`.
- **Hold** also exists as a manual reason (`holdReason` `staff`).
- **Release:** a founder only. One founder alone may release a hold, including one the accountant placed (section 8).
- **Roll back:** one founder, from `scheduled`, `held` (unless held from `rolling_back`) or `completed`, step-up under 300 s, written reason and approval ref (Q-655, Q-677). No separate accountant point.
- Every step-up is checked through the `StepUpVerifier` port, which returns the verified `authTime`. The caller's time is never used. A stale step-up, an unknown ref, someone else's ref or a verifier error is refused `PU-012`; for the create approval, a ref that is not the signer's own is `PU-011`. The approval ref is a format check only here; it is not verified against anything else.
- `Actor` is built from verified claims by the caller; the package does not re-verify it.

### 2. Create
One market, one published, non-withdrawn version at or above the floor, bound to its `contentDigest` and `publishId`. Cohort windows are `canary` then `general`, in the future, ordered, not overlapping. The package takes no tenant list and no values. It is refused when the target is below the newest version any tenant of the market is pinned to (`PU-021`). A target whose `publishId` has an open follow-up may name a canary cohort only (`PU-002` for `general`; ADR-0071 section 4, Q-657); advance holds with `follow_up_open` if a follow-up opens later. A schedule may name `general` alone, because no rule requires a canary (open question Q-761).

### 3. One open schedule per market
`scheduled`, `held` and `rolling_back` are open. `create` is refused while the market has an open schedule (`PU-023`), and the store must enforce this inside the same compare-and-set write as the schedule record, so two racing creates cannot both open. A completed schedule cannot be rolled back while a newer one is open. Parallel schedules for one market are not allowed: they would move the same tenants with separate move records and make roll-back ambiguous (Sam round 1, Medium 2).

### 4. Auto-hold reasons
The schedule holds itself (audited, service actor) and stops all moves when: a tenant move fails or its answer is lost (`move_failed`); a window closes with tenants of its closed list not moved (`cohort_incomplete`); a registry row fails the shape, country, cohort or uniqueness check (`registry_mismatch`); a tenant has no pin (`tenant_unpinned`); a tenant is already on a newer version than the target (`tenant_ahead`, the mover is not asked); the target is no longer allowed: withdrawn, below the floor, or its `contentDigest` or `publishId` no longer matches the schedule (`target_not_allowed`); a follow-up opened before a `general` window (`follow_up_open`); a roll-back move was refused or its answer lost (`rollback_failed`). One doubtful tenant holds the whole market. (Inference: other markets are untouched, since cohorts come from rows checked for the market.)

### 5. Moves, intent and audit
Every state change and every tenant move is written to the `AuditStore` before it happens; a failed audit write refuses the step (`PU-030`). Before each forward or roll-back move the tenant's intent (`moving`, with the version it is on) is saved with compare-and-set, so a hold that lands meanwhile stops the next move and a lost answer (`unknown`) is still rolled back. At most one move can be in flight after a hold. Mover request ids are stable per tenant and attempt. A lost answer retried as `current` is stored as `moved` when the recorded `fromVersion` is not the target.

### 6. Roll-back and its final states
The next `advance` after `rollback` moves every tenant this schedule moved back to the version it came from, outside any window. A tenant whose pin is on neither version is marked superseded. The scheduler passes the expected version to the mover, and the real guard against undoing a newer move is the mover's (CMP-047, UNVERIFIED); if the pre-read fails, the mover is still called. Before each move the earlier version is re-checked (published, not withdrawn, at or above the floor). Per-tenant end states: `rolled_back`, `rollback_blocked` (earlier version no longer allowed; audited, pin stays, not retried), `rollback_superseded` (pin on neither version or no pin; audited, not retried). Schedule end states, both final and both freeing the market: `rolled_back` (every tenant rolled back or superseded) and `rollback_blocked` (any tenant blocked, so the tenants left on the target stay visible). A refusal or lost answer holds the schedule (`rollback_failed`); a founder's release resumes it. A held roll-back cannot be re-approved. A missing index refuses the step (`PU-031`); it never blocks a tenant.

### 7. Late joiners
Each cohort's tenant list (`rosters`) collects tenants seen while its window is open and is closed by the first advance after the window ends. Only tenants on the closed list count as left. A tenant added to the cohort afterwards is audited once (`tenant_joined_after_window`, in `lateJoiners`) and is left for the next schedule. A window never seen open takes the registry rows at closing time as its roster, so all of them count as left and the schedule holds. A closed window is never reopened. Tenants on the closed list that were not moved hold the schedule; roll-back or a new schedule is the way out.

### 8. Accountant approval bound to the schedule
`StepUpVerifier.consume(ref, signer, statement)` spends the accountant's step-up, single use, on a digest of `{country, target, contentDigest, publishId, cohorts, approval ref, request id}`, stored as `approval.statementDigest`. The same step-up is refused (`PU-011`) for any other schedule or request id. A same-request retry replays. A create refused before commit does not spend it; one refused at commit (a racing `PU-023`, or `PU-031` from the store) has already spent it, and is recoverable only because a same-request retry with the same statement is accepted. The real atomic `consume` is UNVERIFIED until CMP-054. The real atomic `consume` is in the CMP-054 row.

### 9. Platform-only audit stream
This port is platform-only. Every entry, tenant moves included, carries the acting staff or service subject and goes to the platform security stream. The real AuditStore must never copy a tenant-move entry into a tenant audit (ADR-0071 section 5). Tenant audit ids include the attempt; a second write of the same id is a retry only if the body matches ignoring `at` (CMP-054). A commit that fails after its audit entry leaves an entry with no outcome entry; a retry reuses the id.

### 10. Stance A (Eldon, 2026-12-04): hold the market and fix; no audited per-tenant exclusion
When one tenant blocks a schedule (unpinned, ahead, mismatched, late, failing), the schedule holds for the whole market. A founder fixes the registry row or the tenant's pin and releases (the tenant is retried), or rolls the schedule back. Nobody can skip a tenant.
- **Why:** a tenant silently left on an old tax pack is a compliance risk (inference: wrong rates on invoices) that is hard to see afterwards; the hold makes the problem loud and keeps every tenant of a market on the same signed version. Tenant numbers in phase 1 are expected to be small, so a market-wide hold should be cheap (UNVERIFIED).
- **Rejected:** an audited per-tenant exclusion by a founder (still leaves a tenant on an old pack and needs rules for who may exclude, for how long and how it is reported); a silent skip (no trace); auto-excluding after N failures (hides the failure).

### 11. Stance B (Eldon, 2026-12-04): one founder alone may release an accountant's hold
The accountant may hold; only a founder may release, alone, with step-up and an audit entry. This is as built.
- **Why:** the hold is a stop, so it has to be easy to place; a founder is accountable for the platform and the fix usually lies in the registry, which the accountant has no role in changing (UNVERIFIED; no registry permission for the accountant is defined here). Requiring the accountant to release would let one absent person freeze a market's upgrades.
- **Rejected:** accountant releases own holds only (a single point of failure and the accountant has no registry access); two-person release (slows a fix; no rule requiring two people for a release was found, UNVERIFIED); a release that needs the accountant's fresh approval (same freeze risk).
- **Risk accepted:** a founder can release a hold the accountant placed for a tax-content reason. Mitigation as built: the release is audited with the founder's reason ref and the hold's code (`heldFor`, which is `staff` for a manual hold); it does not carry the accountant's reason ref or any step-up ref, and neither does the hold entry. Adding both is a CMP-054 follow-up (Q-762). The accountant's boundary approval already bound the schedule's content; the accountant's boundary approval already bound the schedule's content. Whether to notify the accountant on release is Q-762.

## Alternatives rejected
- Several open schedules per market: ambiguous roll-back, double moves (section 3).
- A caller-supplied tenant list or cohort: a caller could pick tenants and skip the registry (section 1).
- A bare accountant step-up as approval: reusable across schedules (section 8).
- Retry forever on a refused roll-back: no exit, nobody can stop it (section 6).
- Counting tenants that join after a window closes: a release could never clear the hold (section 7).

## Consequences
- CMP-053 (#503) implements this. Its README (line 3, open items 5 and 6) and the `scheduler.py` docstring still say no ADR exists; they must be updated to cite this ADR once it is accepted (a change in #503, not here).
- CMP-054 must provide (and put the accountant's reason ref and the step-up refs into hold and release audit entries): UpgradeStore with compare-and-set, request-id uniqueness and one open schedule per market in one transaction, with race tests; AuditStore same-id retry rule and platform-only stream; StepUpVerifier with atomic single-use `consume`. CMP-047: `check_upgrade` refuses a lower target and `rollback` refuses a disallowed target.
- A market-wide hold can delay a tax pack upgrade for every tenant of that market until a founder acts; the runbook line in the README covers it.
- Needs Sam's security review and Eldon's line-by-line (Tier 3). Not verified: any real store, registry or mover behaviour (UNVERIFIED).

## Open questions
Q-760: how long a hold may last before it escalates to the other founder (UNVERIFIED need). Q-761: whether a canary cohort must be mandatory. Q-762: whether the accountant is notified when a founder releases their hold. See docs/open-questions.md.

## Supersedes
none (adds detail to ADR-0071 section 3.2, which stays Proposed)
