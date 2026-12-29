# Security review: ADR-0087 (regional role-assignment store design)

Status: final for the first review round; independent second look still needed before ADR-0087 is Accepted (Tier 3)
Owner: eldon
Reviewer: Claude Opus (subagent, a different model from the author, Claude Sonnet 5.5), 2026-12-03

Frozen review text: ADR-0087 as of commit `4dcacd29` (2026-12-03); this review covers that text only. Text added since then was written by Claude Sonnet 5.5 and Claude Opus 5.5 (the session logs for #479 name the model per session) and has not been re-read by a reviewer other than its author. Security scope changed since the frozen text, including, not limited to (the diff `4dcacd29..b2c70c7b` is the scope; later commits are not covered until this line is moved): `record_apply`, apply receipts and `precheck_apply`; `set_serving` with pinned founder keys; `confirm_enrolment` and the enrolment gate; `home_region` immutability; `deny_pending`; the external high-water mark with prepare, commit and confirm and the one-behind fence; tombstones in the sink and store and the bootstrap refusal; every fence going through `bump_epoch`; the signed `member_binding` row sets and `rebind_subject`; the deprovisioning Owner check; subject-key retirement and Owner continuity; the fake store's test-only key. The founder line-by-line pass is still owed on the text after `4dcacd29`. The owed re-read must be by a model other than Sonnet 5.5 and Opus 5.5, and by a founder line by line.

Plan ID: SEC-024. Required by [ADR-0060](../decisions/ADR-0060-role-assignments-in-regional-store.md) item 15, RULES 42 and [ADR-0035](../decisions/ADR-0035-risk-tiered-review.md) Tier 3. Reviews [ADR-0087](../decisions/ADR-0087-regional-role-assignment-store-design.md) against ADR-0060 items 6 to 14, which come from [adr-0060-security-review.md](adr-0060-security-review.md).

## Verdict
**First draft: REJECT. After the fixes below were written into ADR-0087: ACCEPT WITH CONDITIONS, for the frozen text only** (the fixes close the five High findings in text). A founder re-read the revised ADR on 2026-12-03 (the date of this review) in a line-by-line review and requested the follow-ups below, now written into the ADR; ADR-0087 stays Proposed until that founder confirms them. The reviewing model has not re-read the text added after this review; a different-model re-read is owed before Accept (ADR-0087 header). Follow-ups: field encryption and uniqueness of `member_binding` and `assignment_history`; first-owner step-up check and provisioning-identity residual risk; gateway row (PLT-031) for the latency budget and the gateway epoch-floor store; sink commit order, "head matches" and the sink writer secret; adapter response-signing key and first-owner login waiting for the first confirmed sync; full deprovisioning row list; two new tests; secrets rows before implementation. The direction was never in question; every finding has a bounded fix. 5 High, 8 Medium, 6 Low.

## Scope and method
Design review of a text; no store exists and nothing was tested. Read: ADR-0087, ADR-0060 and its review, action-policy-table (AP-PERM-01), secrets-management, hosting-rules, threat-model, `contracts/engine-adapter.md` `sync_members`, ADR-0039, ADR-0040, ADR-0073. Technology choices, latency and uptime numbers, and legal points per market are UNVERIFIED. No external source was consulted.

## Findings and where each was closed in ADR-0087
### High
- **H1. Approval trust root outside the store.** The writer loaded the approval from the action-policy store, which `S22` holders can write, reopening ADR-0060 H1 one step up. Fix: step-up assertions over the payload hash, signed by identity or WebAuthn, verified by the writer (section 3 step 1); test with a planted approval row.
- **H2. Identity-to-`memberRef` mapping unprotected.** Whoever edits it takes any member's roles without touching the store. Fix: `member_binding` table written only by `assignment-write`, audited, looked up by the store (section 3a, section 4); tamper tests.
- **H3. Widening hold-back not designed; out-of-order sync breaks it.** Fix: `confirmed_version`, effective set = current ∩ set at confirmed version for the gateway and the approval check, full sync after any failure, confirmation only from the adapter's authenticated response, not from an event (section 6).
- **H4. Restore and epoch not recoverable.** The epoch and the "highest ever issued" lived in the restored store; reconciliation used the engine to repair the store, contradicting ADR-0060 item 11. Fix: off-box append-only high-water mark per commit, serve only if the head matches, epoch also held in the sink, reconciliation through `assignment-write` with two-person approval, engine as evidence only (section 5).
- **H5. Unkeyed hash chain does not detect edits.** Fix: chain head anchored off-box each commit with a store-specific key; drift check rebuilds the current set from history and compares (sections 5, 8).

### Medium
- **M1. Race between role check and version lock; single use unclear.** Fix: lock `tenant_version` first; `applied_approval` unique table (section 2, section 3 step 0).
- **M2. Read MAC symmetric, no holders, no replay protection.** Fix: asymmetric signature, gateway `requestId`, short `issuedAt` window, public key only at gateways; secret rows to be added (section 4, Consequences).
- **M3. "Nothing cached" contradicted the epoch floor.** Fix: durable in-country per-tenant epoch floor, stated loss behaviour (section 4).
- **M4. Field encryption breaks uniqueness and lookup; KMS on the hot path.** Fix: per-tenant HMAC blind index; short-lived data key (UNVERIFIED lifetime) (sections 2, 4).
- **M5. Row-level security pitfalls.** Fix: transaction-local setting, `FORCE ROW LEVEL SECURITY`, policies for all roles, snapshot tenant from verified context, pooling test (section 4, section 10).
- **M6. More writers than one.** `remove_member`, role registration, deprovisioning. Fix: all are methods of `assignment-write`; roles accepted only from a signature-verified compiled artifact (S15); last-Owner invariant (sections 2, 3).
- **M7. History kept versus deletion required (ADR-0060 item 14).** Fix: history declared part of the audit trail; crypto-erase on tenant deletion through the one deleting function; legal point P2 left UNVERIFIED (sections 2, 9, 10).
- **M8. Refusal audit lost on rollback.** Fix: refusals audited in their own transaction; fail closed (section 3 step 4).

### Low
- **L1. Snapshot lacked `keyId`, expiry, public-key distribution, `displayName` source.** Closed in section 5.
- **L2. Synchronous standby stated as fact.** Marked UNVERIFIED; the high-water mark catches loss (section 9).
- **L3. Noisy neighbour.** Per-tenant connection and rate limits (section 9).
- **L4. A restore or any failover that is not a clean planned one (an automatic one included) locks out a country.** Reconciliation time target and order in the runbook (section 9); remains a denial-of-service residual risk.
- **L5. Dangling link to this review.** Fixed by this file.
- **L6. Owner lockout.** At-least-one-Owner invariant (section 3).

## Coverage of ADR-0060 items 6 to 14
| Item | Result after fixes |
|---|---|
| 6 Writers | Met in text (H1, H2, M6) |
| 7 Keying and isolation | Met in text (M4, M5) |
| 8 `syncVersion` | Met in text (H3, H4) |
| 9 Deny on outage | Met (M3) |
| 10 No stale reads | Met; primary only |
| 11 Drift | Met (H3, H4: engine only as evidence) |
| 12 Audit | Met (M8) |
| 13 Staff | Met with anchored detection (H5) |
| 14 Residency, lifecycle | Met in text; per-market legal points UNVERIFIED (M7) |

## Residual risk
- A regional store is still a high-value target; compromise of `assignment-write` or the signing keys changes roles for a country. Re-rate T53 and add rows for the identity binding and the high-water mark when ADR-0087 is Accepted.
- Compromise of the provisioning identity together with identity's signing key (`bootstrap_owner` also checks an identity-signed signup assertion, so the provisioning identity alone is not enough): it can create the first owner of a tenant that has none. Mitigation: the first owner's WebAuthn enrolment is checked by `assignment-write` before the owner row is effective; the risk remains until that check is tested. (Author addition after the freeze, not reviewed.)
- Deprovisioning deletes the bootstrap guard, so ADR-0087 section 9 keeps a tombstone (tenant id, deprovisioned-at, no personal data) in the store and the sink; it is never deleted and `bootstrap_owner` refuses a tombstoned tenant id. (Author addition after the freeze, not reviewed.) Secrets rows required before implementation include the per-tenant subject-HMAC key (with the blind-index and envelope keys). Untested until implementation.
- Two founders mean weak separation for break-glass and reconciliation (T52).
- `assignment-write` holds KMS use of `audit-staff-ref-key` for every tenant of its region; the per-call rule (ADR-0087 section 7) is an application check, so a compromised writer credential can compute any staff reference in that region and re-identify staff entries in records it can read (no authority gained). The staff-reference lookup and post-deprovisioning reads of the retained record wait for founder decision Q-836. (Author addition after the freeze, not reviewed; raised in the partner's fix-check of `2a0f9a10`.)
- `recover_owner_binding` rules 3 to 5 were amended in #479 after the freeze (the requesting founder signs with a pinned key, so every recovery carries two distinct pinned founder signatures; the delay is not shorter than the 24-hour review window and fails closed on an overdue or rejected review). Author addition after the freeze, not reviewed by another model, and awaiting the partner's fix-check.
- A restore, a point-in-time recovery or any failover that is not a clean planned one (an automatic one included) denies a country until humans reconcile (L4; ADR-0087 round 20, store identity). For an automatic failover the partner chose this on 2026-12-29 ("A for all" to a list of cards, issue 950, comment 8198821413); Eldon's answer is open.
- Latency and uptime of a per-request primary read are unmeasured (UNVERIFIED).

## Not covered
Code, contract fields (need their own contract ADR), ADR-0039 and ADR-0040, the Tool API wording (GOV-065), vendor and product choice, counsel's view per market.
