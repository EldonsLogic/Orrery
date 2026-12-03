# Security review: ADR-0040 (tenant provisioning service)

Status: final
Owner: partner
Reviewer: Claude Fable 5.2, same-family (Claude), different model from the authors (Claude Opus 5.5 and Claude Sonnet 5.5), 2026-12-02

Plan ID: SEC-028. Security review required by RULES 42 and ADR-0035 Tier 3 (tenancy, secrets handling) for ADR-0040 (PLT-003, Proposed) and its detail doc `docs/architecture/tenant-provisioning.md`. All line numbers are at commit `27b9df9e`. "A n" is ADR-0040 line n. "D n" is detail-doc line n. Other files are named in full.

## Verdict
**ACCEPT WITH CONDITIONS.** 4 High, 9 Medium, 5 Low.

The direction is sound. A resumable step machine that observes before it acts, keeps its state outside the tenant database, never reuses a `tenantId`, refuses secrets pending destruction and serialises legal holds against destruction is the right shape. No finding argues for another design. But the service this ADR creates is the most privileged one on the platform: it creates and destroys every tenant's site, secrets and keys. The text says what the workflow does and almost nothing about what limits the service itself. Every High finding is closed by a requirement, not a change of direction. The conditions are written as new Decision items 10 to 26. Steps that touch the regional assignment store must wait for SEC-024.

## Scope and method
Read at `27b9df9e`: ADR-0040 and its detail doc; ADR-0038, ADR-0039, ADR-0041, ADR-0042 (all Proposed); ADR-0060 and its review; ADR-0005, ADR-0007 (items 1 to 13), ADR-0035 (tier lines); `contracts/engine-adapter.md` (sections 4, 5.2, 5.9, conformance items on provisioning and sync) and `site.schema.json`; in `docs/security/`: secrets-management, data-retention, threat-model, threat-model-contracts, action-policy-table, hosting-rules, and the cited rows of agent-least-privilege and access-policy; PLAN rows and open questions Q-14, Q-129, Q-292, Q-311.

This is a design review of a decision record. Nothing is built, so nothing was tested. Nothing here is a statement about running code. Engine behaviour on the pinned version is UNVERIFIED. Legal points (retention, e-invoice reporting duties, residency) are UNVERIFIED until counsel reviews them. No external source was consulted.

## Findings

### High

**H1. The provisioning service's own authority is not bounded.** (A16, A17, A42; D23, D24, D43, D76)
- One service holds the control-plane database credential `S22` (A17), calls the adapter as `control_plane` (A16), which the contract allows to run `provision_site`, `apply`, `rollback` and `sync_members` for any tenant (`contracts/engine-adapter.md` lines 48 to 50), creates secret metadata and per-workflow store identities (D43), launches the job that holds `S06`, and runs deletion and crypto-shredding (A47 to A49). This is threat T53, rated "gap" with no hardening row (threat-model.md lines 216, 270).
- The checks that protect a tenant from wrongful deletion are rows this same service can write. Approvals are a field of the workflow record (D23). The hold check is a `SELECT ... FOR UPDATE` in the same database (D24, D76). Target-side executors verify fences and operation ids (D76), not approvals or holds. A compromised worker, or anyone with `S22`, can forge "approved, no hold" and destroy any tenant in the region.
- Two services would share the name `control_plane`. `caller.service` is a field, not a proof. Audit could not tell the control plane from provisioning.
- An identity that can mint per-workflow store identities (D43) can mint one that reads any tenant's secrets. ADR-0038 separates administration from use (line 27) but does not stop the administrator from issuing itself a use identity.
- Conditions: items 10, 11, 12.

**H2. The database server admin credential sits in the container that runs engine and app install code.** (A21, A39; D31, D43, D59, D72)
- `S06` is one credential per database server, shared by every tenant on it (secrets-management.md line 19). Step 3 gives it to `provisioning-site-init`, which also creates the site, installs apps and runs `init_adapter_state` "before app installs finish" (A21, D31). Install code (hooks, patches, any vetted component) then runs beside a credential that can read or drop every co-hosted tenant database. ADR-0038 lists `S06` exposure as a residual risk for break-glass only (line 49, point 3).
- Before `adapter_sites` exists, nothing proves a leftover database or site folder belongs to this workflow. "Verifies target match" (D59) has nothing to match against. Cancel deletes a "partial/empty site & DB" (A39, D72) with the same credential and no stated emptiness or ownership test. ADR-0041 line 26 marks this crash case UNVERIFIED ("a retry re-runs provisioning"); ADR-0040 states it as solved.
- A site-init container can outlive the worker's lease. Fencing is stated for control-plane writes (D53) and destructive calls (D76), not for a running job that still holds `S06`.
- Conditions: items 13, 14.

**H3. The assignment-store steps contradict or ignore Accepted ADR-0060.** (A17, A26, A47; D36)
- A26 and D36 still say the external-store move is blocked on Q-292. Q-292 is resolved and ADR-0060 is Accepted (open-questions.md line 259).
- ADR-0060 item 6 (line 29) names provisioning as the one exception writer: the first owner assignment, once, from the verified signup identity, audited. ADR-0040 never says who writes it. The request holds an "owner membership ref" (D17) and Step 7 expects a store-issued `syncVersion` (A25, A26) from a store that has no design (SEC-024 is `todo`, PLAN line 433).
- The same item says `S22` and the provisioning workflow give no write access to assignments. A17 puts workflow state under `S22`, and secrets-management.md line 36 calls `S22` the credential of the "workflow/audit/assignment DB", held by "control-plane and provisioning services".
- ADR-0060 item 8 (line 31) requires snapshots bound to tenant, version and content hash. Steps 7 to 9 do not mention it.
- ADR-0060 item 14 (line 37) requires the tenant's assignment records to be deleted, "to be added to the deprovisioning steps with ADR-0040". A47 does not list them and A17 describes the control-plane database as what survives.
- ADR-0060 item 15 (line 38) forbids any code that reads or writes the store before its design ADR is accepted and reviewed.
- Condition: item 15.

**H4. Deprovisioning can destroy e-invoice duties in flight.** (A43, A47, A48; D80, D85)
- Step 1 halts e-invoice submissions (A43). Step 6 destroys `Z1` to `Z5` (A48). ADR-0042 line 55 says a simplified invoice is never dropped and late reports keep being sent. ADR-0042 line 53 lets a buyer receipt with a signed QR leave before reporting completes. A tenant deleted with rows in `PENDING_SIGN` or `READY_TO_SUBMIT` has invoices in buyers' hands that can never be reported. This cannot be undone.
- `final_export` (A44) runs after the halt, so the export can hold submissions with no final status. data-retention.md line 134 requires the signed e-invoice archive in the export.
- ADR-0042 open question 3 (line 120) has not decided where the chain and outbox live. If they are in the engine database, A47 deletes them with the site.
- The legal effect is UNVERIFIED. The design risk is not.
- Condition: item 16.

### Medium

**M1. Authorisation of a deletion has gaps.** (A42; D76, D138) "Trial that never went live" skips the dual gate (D138) and rests on a lifecycle label; a wrong or forged label removes the gate. The owner request has no step-up, no notice to other admins and no row in action-policy-table.md (it has no tenant-deletion or legal-hold row, though data-retention.md line 102 calls holds R4). With two founders the "second staff approval" can be the requester's only colleague or the requester (T52). Grace, backup and recovery periods are undecided (data-retention.md D-1, D-5; secrets D-3); the ADR does not say an unset period means no deletion. Condition: item 17.

**M2. The recovery window recovers nothing useful.** (A33, A48, A49) Step 6 destroys `S05`, `S08`, `S09`, `S21` and the e-invoice keys, then waits. `S21` decrypts password fields in the tenant database and exists only in the store (ADR-0038 line 34 excludes `site_config.json` from backups). A restore inside the window gets a database it cannot fully read. data-retention.md line 136 says keys are "scheduled for destruction"; A48 says "destroy". Who may cancel a deletion in the window, and how a tombstoned `tenantId` with `pending_destruction` secrets (A33) is restored, is unstated. Condition: item 18.

**M3. The deletion list is incomplete.** (A47, A48, A50) Missing: connector credentials `S11` (secrets-management.md line 183 destroys them at tenant deletion) and their revocation at the provider; tenant-scoped webhook secrets `S12` and `S13`; open support grants `S17`; the tenant's memberships and invites in identity; per-tenant store policies and workload identities; sub-processor deletion and its confirmations, which the certificate must carry (data-retention.md lines 142, 180). Condition: item 19.

**M4. Nobody owns the creation of `S09` and `S07`.** (A20; D30) ADR-0038 line 27 lets site-init generate `S05`, `S08`, `S21` only. A20 creates `S09` in Step 2, before the site exists, with no named identity, and does not say who installs it in the site. The only stated reader is the gateway (secrets-management.md line 22). Left open, the provisioning service will end up holding every site's impersonation credential. Condition: item 20.

**M5. Hardening is proven once, and two settings are not proven at all.** (A22, A27, A66; D32) "Administrator login off" and "customer login off" are UNVERIFIED with no fallback named. Hardening settings are not in the drift fingerprint (ADR-0039 line 49), so a later change goes unseen. Between Step 3 and Step 4 the site has default settings; safety rests on no route and a private network, which the ADR does not state. Condition: item 21.

**M6. Who may resume or cancel is undecided.** (D52, D160) D-3 is open. A resume sets the blocked step to `pending`. Blocks include security signals: drift mismatch (D69), foreign or `pending_destruction` secrets, a different target (D62). One person can wave these through. Condition: item 22.

**M7. Audit integrity and retention.** (A51; D90) Audit records sit in the database the audited service writes with `S22`. No hash chain, no off-box export (T56), no tenant visibility for staff actions (ADR-0007 item 7). "Operational traces follow short operational retention" conflicts with data-retention.md lines 122 and 158: audit is kept for the tenant's life and then the longest statutory period. Condition: item 23.

**M8. Residency and personal data in the workflow record.** (A17; D17) "Regional" is weaker than "in-country" (the same point as ADR-0060 item 14). The record holds the verified caller identity and an owner reference and outlives the tenant. data-retention.md line 181 allows a tombstone of tenant id and deletion date only. Legal position UNVERIFIED. Condition: item 24.

**M9. Signup abuse, and the review gate sits too late.** (A16, A28, A34; D71, D95) ADR-0005 line 11 requires team review "before it is built". A28 checks it at Step 10, after secrets, database and site exist (D45 repeats the rule but no earlier step enforces it). A verified identity is cheap, so signups can exhaust a region (D71) or burn names: tombstones are permanent (A34) with no release path and no reserved-name list in the ADR. Condition: item 25.

### Low

**L1. Tenant id format is open.** (A32) Identifiers are "pure functions" of `tenantId`, yet Q-311 has not fixed its format (hyphens against underscores). Database names and paths built from it need one validated format. Condition: item 26.

**L2. The invisibility probe is a point-in-time check.** (A28) It runs once at Step 10. An engine or gateway upgrade can reintroduce markers. Condition: item 26.

**L3. Holds and backup expiry.** (A45) data-retention.md line 153 stops backup expiry for held tenants. The ADR stops later steps only. Condition: item 26.

**L4. Sandbox sites.** (D17, D159) D-2 is open. The contract lets `system` and `agent` apply on a sandbox (engine-adapter.md line 49). `siteClass` must come from platform state and a sandbox must never hold production data or a production host. Condition: item 26.

**L5. Stale references and order.** (A7, A26, A65; D144 to D155) "Open PR" wording and Q-292 are out of date. The test table carries reviewer nicknames, and PROV-T39 sits after T42. ADR-0040 relies on ADR-0038, ADR-0039 and ADR-0041, all Proposed; accepted first, its secret ids and identities would point at nothing accepted. Condition: item 26.

## Cross-ADR conflicts that touch ADR-0040
| With | Conflict | Finding |
|---|---|---|
| ADR-0060 (Accepted) items 6, 8, 14, 15 | Stale Q-292 text; unnamed bootstrap writer; `S22` reach; no snapshot binding; assignment records not deleted; order | H3 |
| ADR-0038 detail, `S22` row (secrets-management.md line 36) | Calls `S22` the "assignment DB" credential held by provisioning; ADR-0060 item 6 forbids that. Fix belongs to ADR-0038's detail doc | H3 |
| ADR-0038 item 5 (line 27) | Site-init generates `S05`, `S08`, `S21` only; ADR-0040 Step 2 also creates `S09`, `S10b`, binds `S07` with no identity named. ADR-0038 has site-init span `create_site` and `harden_site`; A21 uses it in `create_site` only | M4 |
| ADR-0038 SEC2-T27, D-3 (secrets-management.md lines 183, 204) | `S11` destroyed at deletion and a waiting period before destruction; A48 omits `S11` and destroys before waiting | M2, M3 |
| ADR-0041 line 26 | Marks the crash between engine provisioning and the site row UNVERIFIED; A21 and D59 claim deterministic repair | H2 |
| ADR-0042 lines 53, 55, 120 | "Never drop the invoice" against "halt submissions" then destroy keys; chain location undecided | H4 |
| ADR-0039 lines 46, 48 | Consistent with Steps 7 to 9 (one fence, store-issued version). Its line 36 carries the same stale Q-292 text | H3 |

## The four hold questions (PR #443)
| Q | Answer | Evidence |
|---|---|---|
| Q1 | No security review of ADR-0040 was on file at `27b9df9e`; this is the first. It meets RULES 42 as written (a different model). A non-Claude or founder review is still advisable: authors and reviewer are one model family, and Tier 3 needs Eldon's review in any case. Suggested scope: H1 to H4 and the condition text | A5; `docs/security/` holds only the ADR-0060 review; ADR-0035 line 14. Earlier PR review logs exist (docs/log, 2026-11-16 to 11-21); I did not read them |
| Q2 | Confirmed, but it is outside ADR-0040. ADR-0038 states the fallback signer as a founder decision, "decided now"; ADR-0042 calls it proposed and "not yet approved", with looser conditions. It touches ADR-0040 only at Step 6: in fallback mode `Z1` is a stored value, so destruction must cover the wrapped copy | ADR-0038 lines 25, 37; secrets-management.md line 205; ADR-0042 lines 126 to 129 |
| Q3 | Confirmed open in the text at `27b9df9e`: ADR-0038 precondition, open questions 1, 3, 4, 5 unanswered, Tier 3 review pending. Question 3 bears on ADR-0040 (H4) | ADR-0042 lines 5, 6, 100, 118, 120 to 122 |
| Q4 | Yes for the parts that touch the store: Steps 7 to 9, the first owner assignment and assignment deletion. Steps 1 to 6 and 10 do not need it. Either sequence ADR-0040 after SEC-024, or accept it with item 15, which defers those parts. Founder decision; I recommend the second only if items 10 to 26 are written first | ADR-0060 lines 29, 31, 37, 38; PLAN line 433 |

## Residual risk after the conditions
- Provisioning stays a regional high-value target (T53). The conditions narrow what a compromise can do and make it detectable. They do not remove it.
- With two founders every two-person rule is weak (T52).
- Several controls rest on engine behaviour that is UNVERIFIED until the bench tests run.
- The conditions are requirements on a design with no code. They are worth nothing until tests prove each one.

## What this review does not cover
ADR-0038, ADR-0039 and ADR-0042 themselves (each needs its own review); contract changes; `scripts/provision_tenant_site.py` and any other code; PR #277, PR #443 and any GitHub state; the earlier PR review logs; placement policy; counsel's questions.

## Conditions to write into ADR-0040
New Decision items. Where one is stricter than items 1 to 9, it wins.

10. **Bounded authority (H1).** The provisioning service has its own workload identity (`S03`), separate from the control plane's, and every callee authenticates that identity, not a declared `caller.service`. The adapter logs the real workload identity on each call. Its control-plane database role can write only its own workflow tables. It cannot write approvals, legal holds, lifecycle state, role assignments or past audit records.
11. **Destruction is authorised at the target (H1).** Each executor that deletes a site, destroys a secret or shreds a key verifies for itself a signed approval record bound to `tenantId`, action and expiry, and reads hold state from the hold's own writer. A missing, invalid or expired record refuses the call. The workflow row alone authorises nothing destructive.
12. **Fixed secret policies (H1).** Per-workflow store identities come only from fixed, reviewed policy templates. Provisioning can instantiate a template only for a `tenantId` with an active workflow at the matching step. It cannot write or widen policy. Every issuance is audited, and an issuance outside a running step alerts.
13. **`S06` never shares a process with engine or app code (H2).** A minimal bootstrap job holds `S06`, creates the empty database and that site's own database user with rights on that database only, writes an ownership marker (`workflowId`, `tenantId`) and exits. Site creation, app install, `init_adapter_state` and hardening run with `S05` only. If the pinned engine cannot do this (UNVERIFIED), this ADR is revised before production; `S06` is never passed to install code.
14. **Ownership before reuse or deletion (H2).** Leftover databases or site folders are reconciled, and partial sites are deleted on cancel, only when the ownership marker matches the current workflow and no business record exists. Anything else blocks for a human. Bootstrap and site-init jobs carry a credential bound to `workflowId`, step and fencing token, valid no longer than the lease, and are stopped when the lease is lost.
15. **Assignment store per ADR-0060 (H3).** The Q-292 "blocked" wording is removed. Provisioning writes exactly one assignment: the first owner, once, from the verified signup identity, through the assignment-write service, audited. Neither `S22` nor any provisioning identity gives other write access to assignments. Steps 7 to 9 accept only snapshots bound to tenant, `syncVersion` and content hash (ADR-0060 item 8). `delete_site` deletes the tenant's assignment records and `verify_and_certify` probes for them (item 14). None of this is implemented before the SEC-024 design ADR is Accepted with its security review (item 15).
16. **E-invoices drain before destruction (H4).** `close_access` stops new issuance but lets signing and submission run until every submission is terminal (cleared, reported, or rejected and recorded). `final_export` starts only then and includes the signed archive with final statuses. `destroy_secrets` refuses while any submission is not terminal. A submission that cannot finish blocks for a human.
17. **Deletion authorisation (M1).** Tenant deletion and legal-hold set and lift get R4 rows in the action policy table before any code: owner request with fresh step-up, notice to every other owner and admin, and a second approver who is not the requester. "Never went live" is derived from recorded facts (no public route ever bound, no posted document, no issued e-invoice), not from the lifecycle label; otherwise the dual gate applies. An unset grace period, backup period or recovery window means no deletion.
18. **A real recovery window (M2).** `destroy_secrets` disables secrets and schedules destruction. `S05`, `S21` and the backup DEKs stay recoverable until `crypto_shred`. This ADR names who may cancel a deletion inside the window (owner request plus second approver), how the same `tenantId` is restored, and what is not restored (e-invoice keys, connector credentials).
19. **Complete deletion list (M3).** Add: connector credentials `S11`, revoked at the provider and then destroyed; tenant-scoped webhook secrets `S12` and `S13`; open support grants `S17`; the tenant's memberships and invites in identity; per-tenant store policies and workload identities; and sub-processor deletion requests, with confirmations recorded in the certificate.
20. **`S09` and `S07` (M4).** This ADR names the identity that generates `S09`, installs it in the site and writes it create-only. No provisioning identity can read `S09` after creation. The same is stated for the pool `S07` binding.
21. **Hardening (M5).** If "Administrator login off" or "customer login off" cannot be proven on the pinned version, this ADR names the replacement control before production and Step 4 blocks until then. Hardening settings join the drift fingerprint and are re-checked on every drift check and engine upgrade. From `create_site` to `ready` the site is reachable only from the provisioning network.
22. **Resume and cancel (M6).** D-3 is closed before acceptance. Resuming a block raised by a security signal (drift mismatch, foreign or `pending_destruction` secret, different target, hardening or invisibility failure) needs two people and a written reason. Resume always re-runs observe and verify. Agents never resume or cancel.
23. **Audit (M7).** Provisioning and deprovisioning audit records are append-only for the service, hash-chained and exported off-box (T56), and kept for the tenant's life plus the audit-log period in [data-retention.md](../security/data-retention.md) section 9. Staff actions (start, resume, cancel, approve, hold) are visible to the tenant.
24. **Residency and minimisation (M8).** "Regional" means in the tenant's country, including backups, replicas and logs. The workflow record holds opaque references, never names, emails or phone numbers. At certification the request and identity references are removed; only the tombstone and evidence hashes remain. The legal position per market is UNVERIFIED.
25. **Signup and slugs (M9).** No tenant resource (secret, database, site) is created before the build is `team_reviewed` (ADR-0005); `reserve` checks it, not only Step 10. Open workflows are capped per identity and per region. `reserve` checks a reserved-name list. A tombstoned slug is released only to the same verified customer, by a two-person audited action.
26. **Smaller rules (L1 to L5).** The canonical `tenantId` format (Q-311) is fixed and validated at generation before any code. The invisibility probe re-runs on every engine or gateway version change. A legal hold also stops backup expiry. `siteClass` comes from platform state; a sandbox never holds production data or a production host. Stale "open PR" and Q-292 references and reviewer nicknames are removed, and this ADR is not Accepted before ADR-0038, ADR-0039 and ADR-0041.
