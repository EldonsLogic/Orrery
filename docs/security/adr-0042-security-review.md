# Security review: ADR-0042 (ZATCA Phase 2: vendor the pure core, rebuild state)

Status: final
Owner: partner
Reviewer: Claude Fable 5.2, same-family (Claude), different model from the authors (Claude Opus 5.5), 2026-12-02

Plan ID: SEC-028. Security review required by RULES 42 (`docs/RULES.md` line 63) before [ADR-0042](../decisions/ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md) may move to Accepted. Line numbers refer to files at commit `27b9df9e`.

**Tier 3 notice.** ADR-0042 is rigid-zone content (e-invoicing, hash chain, key custody). This security review does NOT replace the founders' Tier 3 line-by-line review (ADR-0031, ADR-0035; ADR-0042 lines 5 and 100). It is one input to that review.

## Verdict
**ACCEPT WITH CONDITIONS.** 3 High, 8 Medium, 4 Low.

The direction is sound: vendor only stateless XML and crypto structure, rebuild the chain, outbox, hooks and key custody, and take no upstream arithmetic. No finding argues for another option. But the text at `27b9df9e` cannot be accepted as it stands. Two High findings are contradictions with ADR-0038 that need the founders' own words (H1, H3), and one is a missing failure case (H2). The ADR's own preconditions are also still open (Q3 below). Every finding is closed by a requirement or a recorded founder decision, not by a change of direction. This verdict is a security opinion only; the founders' Tier 3 line-by-line review is still required and is not replaced by it.

## Scope and method
Read at `27b9df9e`: ADR-0042, `docs/compliance/zatca-erpgulf-evaluation.md`, `docs/compliance/e-invoicing.md`, ADR-0038 and `docs/security/secrets-management.md` in full, ADR-0039 Decision, ADR-0040 item 8, ADR-0060 Decision, and by search: threat-model, threat-model-contracts, action-policy-table, agent-least-privilege, hosting-rules, data-classification, data-retention, `docs/PLAN.md`, `docs/GATES.md`, `docs/open-questions.md`, two CMP-033 session logs. Read-only `gh` reads of PR #124, #128, #277 and #443 (#124 comments truncated at about 3,800 characters each; #128 and #277 only as short extracts).

Design review, nothing tested. No code exists for Phase 2. The upstream ERPGulf source and the ZATCA publications were not re-opened; every ZATCA fact is the ADR's own citation, not re-checked, and anything about ZATCA server behaviour is UNVERIFIED. Legal points (retention, residency) are UNVERIFIED until counsel. Note on authorship: the draft is Claude Opus 5.5 (line 105); the 2026-11-18 and 2026-11-20 amendments were written with Gemini 4 models (session logs of those dates).

## Findings

### High

**H1. Two ADRs name two holders of the chain, and the engine-database option leaves the signer with nothing independent to check.** (lines 46 to 48, 66, 120; ADR-0038 lines 22, 23, 27, 49)
- ADR-0042 allocates ICV and PIH in the engine database inside `on_submit` (lines 47, 66) and assumes that placement in Open question 3 (line 120). ADR-0038 line 22 says the signer "atomically reserves and checks" the request against the unit's ICV counter and PIH chain, "held by the signer or compliance submission store per ADR-0042, not trusted from a caller-asserted field". That reads as a second allocator, in a different store.
- Under the engine-database option, the "durable authorised issuance record" is a `PENDING_SIGN` row written with the tenant database credential S05. S05 is readable by every engine worker of the bench pool (secrets-management line 18; ADR-0038 line 27 and residual risk 1 at ADR-0038 line 49). The signer authorises by pool placement, not by tenant (ADR-0038 line 23).
- Result: a compromised pool worker can write a row for any co-hosted tenant and have it signed. A non-exportable key stops key theft. It does not stop "forged invoices in the tenant's name", which is the stated impact of T10 (threat-model line 110).
- Open question 3 is therefore a security decision, not a placement detail. This review does not answer it. Engine database: one transaction with posting, but the signer needs its own check. Separate compliance store: independent of the pool worker, but allocation is no longer atomic with `on_submit`.
- Conditions 1 to 3 hold under both options.

**H2. A restore or direct edit rewinds the chain, and the ADR is silent.** (lines 47, 50, 56)
- Daily per-tenant backups and scheduled restore tests are a hosting rule (hosting-rules line 15). A restore of the tenant database returns an older chain head. The unit then reissues ICVs and hashes that ZATCA and buyers have already seen, with different content. `READY_TO_SUBMIT` rows created after the backup vanish and are never reported, against line 55 ("never drop").
- "Immutable" (lines 47, 50, 56) is enforced only by engine hooks. Anyone holding S05, or break-glass S06 or S08, can update the rows directly. Nothing verifies the chain on read, and no copy of `signed_xml` exists outside the tenant database.
- The threat model covers ZATCA only as key custody and says so (threat-model line 30). Chain rollback and tampering have no threat row.
- This is the same shape as H3 in the ADR-0060 review. Conditions 4 and 5.

**H3. The pilot fallback signer is "decided" in ADR-0038 and "not yet approved" in ADR-0042, with different conditions, and it collides with the SEC-011 gate.** (lines 49, 84, 101, 126 to 130; ADR-0038 lines 25, 37; secrets-management line 205)
- ADR-0038 line 25: "Per founder decision (2026-11-18) ... the fallback in-process signer key is permitted". ADR-0038 line 37 lists it under "Decided now". Decision D-4 is "Resolved" (secrets-management line 205). ADR-0042 line 126: "not yet approved", awaiting both founders on PR #124 and #128. Each ADR cites the other as its basis.
- Both PRs are merged (2026-11-19, 2026-11-20). No sign-off on the exception appears in the #124 comments. The named venue no longer exists.
- The conditions differ. ADR-0038 line 25 adds a trigger (only if first-pilot hosting lacks in-country `secp256k1` KMS or HSM), a per-tenant process, and decrypt for one signature then zeroize. ADR-0042 lines 127 to 129 have no trigger and no single-signature rule, and say only "isolated signer process", never shared across tenants (line 128). "Immediately zeroized" is not shown to be achievable in a Python process (UNVERIFIED).
- Lines 49 and 101 make SEC-011 (G3) a hard gate before any production tenant key or CSID. The exception lets a pilot key live in process memory "before G3" (line 129). Pilots come at G2 (GATES lines 34, 41). If the first pilot issues real Saudi invoices, the two rules cannot both hold.
- Accepting all four ADRs unchanged (PR #443) would accept both readings at once. Condition 6.

### Medium

**M1. Signing has no terminal failure state.** (lines 48, 50) "Retries ... until signing succeeds" never ends for an expired or revoked CSID (secrets-management line 57), a disabled key after compromise (secrets-management line 58), or a key retired at renewal, where the old key is kept only for reporting retries (secrets-management line 56). Whether a row hashed before renewal may be signed with the new key is unstated. Eldon's re-review on PR #124 (2026-11-19) asked for a terminal path before Accepted; it is not in the text. A signer retry after a lost reply must also be safe: same unit, ICV and hash is the same request. Condition 7.

**M2. Outbox semantics are incomplete.** (lines 48, 53, 54) No rule says whether a unit's outbox submits in ICV order (ZATCA's behaviour is UNVERIFIED). Nothing makes a row claim exclusive, so two workers can send the same invoice. "Explicit state reconciliation" for `409` is undefined. A B2C receipt waits on the async signer (line 53), which is a founder decision that is not recorded. The first and last points are from Eldon's re-review and are still open. Condition 8.

**M3. Checks may run after the chain link is spent.** (lines 40, 47, 83) Mismatch assertions run "before signing" (line 40). Allocation happens earlier, in `on_submit` (line 47). A check that fails in the worker leaves a posted invoice with a consumed ICV and no valid e-invoice. Atomicity with `on_submit` also assumes no commit inside the engine's submit path, which is UNVERIFIED for the pinned engine. Condition 9.

**M4. Untrusted text enters the XML, and ZATCA responses are trusted by default.** (lines 34, 39, 50, 54, 56) Buyer names, addresses and item text come from customer documents (AGENTS principle 7; data-classification line 108). The pure-function rule (line 39) says nothing about escaping. By the ADR's own account, upstream hashes a hardcoded string for part of the signed structure (line 34) and uses XSLT (`removetags`). Parser hardening is not required anywhere. ZATCA warnings are stored for operators (lines 50, 54) with no size limit or untrusted-data rule; rejections do go through the error model (line 56). Condition 10.

**M5. Endpoint and environment binding is dropped and not rebuilt.** (lines 41, 88, 130; ADR-0038 lines 13, 26) Upstream URL routing is dropped (line 41) and nothing replaces it. Nothing says the ZATCA endpoint is fixed by deployment, on the egress allow-list (hosting-rules line 22; T39), or that a sandbox key can never sign a production invoice. CMP-004 must test a non-exportable KMS key (line 130) while hosting and KMS are not chosen (ADR-0038 line 13; PLAN line 218); where that test key and the sandbox CSID secret live is unstated. Condition 11.

**M6. CSR signing and onboarding fall between the two ADRs.** (lines 32, 41, 88; ADR-0038 lines 16, 20; secrets-management line 48) The CSR is "signed by `Signer` with Z1" (secrets-management line 48), but `Signer` signs only "a canonical payload or non-ZATCA digest" (ADR-0038 line 16) and must not be a digest oracle (ADR-0038 line 20). No typed CSR operation is defined in either ADR. ADR-0042 vendors `create_csr` (line 32) and allows "opaque signing callbacks/keys" (line 39); whether the upstream function can sign without holding the key is UNVERIFIED. Onboarding calls are dropped (line 41), not rebuilt in section 2, owned by CMP-007 at G2 (PLAN line 103), yet required for the G1 sandbox run (line 88). Condition 12.

**M7. Deprovisioning conflicts with "never drop" and with retention.** (lines 55, 66; ADR-0040 lines 43, 47, 48) ADR-0040 halts e-invoice submissions, deletes the tenant database and destroys Z1 to Z5. `PENDING_SIGN` and `READY_TO_SUBMIT` rows are dropped unreported. `signed_xml` lives in that database (lines 66, 120), while issued e-invoices need an immutable archive for the pack period (data-classification line 98; data-retention lines 36, 114, 134). ADR-0042 does not name the archive. Legal effect UNVERIFIED. Condition 13.

**M8. The plan and the ADR disagree, so CMP-004 looks ready to build.** (lines 5, 6, 61, 100, 102; PLAN lines 72, 100, 398) Line 102 keeps CMP-033 `doing` until acceptance; PLAN line 398 says `done`. SEC-002 is `done` (PLAN line 72) with ADR-0038 still Proposed. So every dependency of CMP-004 is `done` and a plan row is the permission to code. Line 100's "ADR-0038 must be merged" is met literally, yet ADR-0038 is not accepted. Lines 5, 6 and 126 still point at closed PRs. Condition 14.

### Low

**L1. New engine records are not tied to ADR-0039 or the action policy.** (line 56; ADR-0039 lines 23, 49, 53) The chain head, `ZATCA Submission` and unit records need zero permissions for automatic roles and a place in the drift fingerprint. Agents cannot submit (ADR-0039 line 53), which is good. Rectify, resubmit and unit onboarding have no action-policy row (action-policy-table lines 148, 202). Condition 15.

**L2. Logs and personal data.** (lines 47, 54) Canonical and signed XML hold buyer personal data (data-classification line 98). The outbox sends the Z3 secret on each call. Nothing forbids logging bodies or the authorisation header. Condition 16.

**L3. Supply chain rests on one person and an open pin.** (lines 38, 70, 107, 122) One founder watches upstream (line 70). The pin is left to the import PR (line 122). The "pure core" needs heavy adaptation (line 107), so it must be reviewed as new code. Condition 16.

**L4. Clock.** (lines 47, 55) `generated_at` anchors the 24-hour duty and `SigningTime` is signed, but no trusted time source is required. Condition 16.

## Cross-ADR conflicts
| With | Conflict | Finding |
|---|---|---|
| ADR-0038 item 3 (lines 22, 23) | Chain holder and allocator; pool-level signer authorisation | H1 |
| ADR-0038 item 3 (line 25), item 9 (line 37), D-4 | Fallback signer status, conditions, SEC-011 gate | H3 |
| ADR-0038 items 1, 3, 4; secrets-management lines 48, 56 to 58 | CSR signing operation; key renewal against unsigned rows | M1, M6 |
| ADR-0040 item 8 (lines 43, 47, 48) | Halt and delete against "never drop" and the archive | M7 |
| ADR-0039 items 1, 9, 10 | New records outside the mapping and drift check | L1 |
| ADR-0060, SEC-024 | None. ADR-0042 does not use the assignment store | Q4 |

## The four hold questions
- **Q1. Reviewed by a different model or founder? Partly, until now.** PR #124 had a Gemini 4 Hydrogen review of the first draft (2026-11-18) and Eldon's review and re-review (2026-11-19). Those were design and Tier 3 content reviews. No security review was recorded, and `docs/security/` holds none for ADR-0042. This review meets the letter of RULES 42. A non-Claude read is still advisable, and since Gemini wrote the amendments, a third family or a founder is the independent one for H1 to H3. The Tier 3 founder review is required either way.
- **Q2. Does ADR-0038 item 3 conflict with ADR-0042? Confirmed**, on three points: approval status, the conditions of the exception, and who holds and allocates the chain (H1, H3).
- **Q3. Are the preconditions still open? Confirmed.** ADR-0038 is Proposed (ADR-0038 line 3). Open questions 1, 3, 4 and 5 are unanswered (lines 118 to 122). "Approved by" is pending the line-by-line review (line 5). Three points from Eldon's re-review, marked "before Accepted", are not in the text (M1, M2). PR #443 changes status lines only, after "a summary", and leaves line 5 as it is.
- **Q4. Sequence after SEC-024? Not applicable to ADR-0042.** It has no dependency on the role-assignment store. The question belongs to the ADR-0039 and ADR-0040 reviews (ADR-0039 line 36 and ADR-0060 item 15 point that way).

## Residual risk after the conditions
- Detection of a rewind happens at signing time, not at allocation, so a rewound unit can allocate a few links before it is frozen.
- A compromised pool worker can still submit a real invoice through the normal path for a co-hosted tenant. The conditions make forged issuance detectable and bind it to a human posting; they do not remove the shared-pool risk (ADR-0038 residual risk 1).
- The conditions are requirements on code that does not exist. They are worth nothing until CMP-004 tests prove each one.
- Canonicalisation, the signed-properties hash and QR tags stay UNVERIFIED until the ZATCA SDK validator and sandbox pass (line 114). A hashing defect found late poisons every link already allocated.

## What this review does not cover
The upstream source; the ZATCA specifications; tax arithmetic and accountant review; ADR-0038, ADR-0039 and ADR-0040 as a whole (each needs its own review); the choice of KMS; any code. It is not the Tier 3 line-by-line review.

## Conditions to write into ADR-0042
Paste as a new Decision section 6, "Security conditions (SEC-028)". They bind the import PR and CMP-004. Where an item is stricter than sections 1 to 5, the item wins.

1. **One allocator (H1).** Exactly one component allocates ICV and PIH for a unit. The signer never allocates. Before acceptance: both founders answer Open question 3 in this ADR, and ADR-0038 item 3 is amended in the same change so the two texts name the same holder.
2. **Signer record (H1, H2).** The signer keeps, per unit, a record of every ICV and invoice hash it has signed, in a store the engine workers cannot write. It refuses a different hash for an ICV it has already signed, and a PIH that contradicts the hash it holds for the previous ICV. The same unit, ICV and hash is treated as a retry. Rows may still be signed out of ICV order, as section 2 allows.
3. **Issuance is bound to a human posting, and workers are separate (H1).** The signer signs only when the issuance record carries proof, which the engine workers cannot forge, that an authenticated human posted that invoice in that tenant, bound to tenant, unit and invoice (for example a gateway-signed assertion; the mechanism is for the design). A row in the engine database is not proof on its own. The signing and outbox worker runs under its own workload identity, not the pool-shared engine worker identity. Only it reads the Z3 secret, and it cannot read another tenant's.
4. **Restore and rollback (H2).** After any restore of a tenant database, every unit is frozen until its chain is reconciled against the signer's record and the off-database archive. A refusal under item 2 freezes the unit and alerts. No ICV is ever signed twice with different content. A runbook and a test cover this.
5. **Tamper evidence (H2).** Each `signed_xml` and its submission record is copied to an append-only archive outside the tenant database when it is signed. A scheduled job re-verifies every unit's chain and stored signatures and alerts on any mismatch. The chain tables give engine roles no update or delete.
6. **Fallback signer (H3).** The pilot fallback is not available until both founders record approval in a dated ADR or log entry that names its conditions. Before acceptance: ADR-0038 item 3, item 9 and D-4 and this ADR's dated note are made to say the same thing in one change. The conditions are the stricter set: per-tenant isolated process, key wrapped under KMS, no engine worker access, used only when first-pilot hosting has no in-country `secp256k1` KMS or HSM, replaced before G3. The ADR states whether a pilot may hold a production CSID before SEC-011, and if so which SEC-011 controls apply to it.
7. **Signing failure (M1).** `PENDING_SIGN` has a terminal `SIGN_FAILED` path. A permanent signer error (unit inactive, CSID expired or revoked, key disabled) stops retries, freezes new allocation on that unit, alerts an operator and raises a compliance event. The row keeps its ICV and stays in the chain. The ADR states which key signs a row allocated before a renewal.
8. **Outbox (M2).** A row is claimed by one worker at a time. The ADR states the submission order rule for a unit (strict ICV order unless the sandbox proves otherwise) and what reconciliation after `409` does. Before acceptance: the B2C receipt timing in section 2 is recorded as a founder decision.
9. **Check before allocating (M3).** Every deterministic check (amount and VAT mismatch, unit active, CSID valid, local schema validation) runs before the chain lock in the same transaction, so a failure rolls back the submit and spends no ICV. A bench test proves that the submit path commits once.
10. **Untrusted data (M4).** All values enter XML through the element API, never by string building. Control characters are rejected. Parsers run with entities, DTDs and network access off. The XSLT is a fixed stylesheet with no extension functions. ZATCA responses are untrusted: size-limited, parsed the same way, mapped through the error model, never passed to a model as instructions.
11. **Environment binding (M5).** ZATCA endpoints are fixed per environment by deployment configuration, never by tenant or record data, and are the only hosts on the worker's egress allow-list, with TLS verification on. Each unit and key is bound to one environment and the signer refuses a mismatch. The ADR names where the CMP-004 test key and sandbox credentials live. Test keys are generated at test time and never committed.
12. **CSR and onboarding (M6).** Key generation and CSR signing are one typed signer operation that builds the CSR inside the signer from validated unit data. No vendored function receives a private key. The G1 sandbox onboarding path follows SEC2-011 and SEC2-015 and is named in the plan.
13. **Deprovisioning and archive (M7).** Tenant deletion first drains or records every `PENDING_SIGN` and `READY_TO_SUBMIT` row. The final export includes signed XML, submission records and the chain. The ADR names the immutable archive and its retention owner. Legal points stay UNVERIFIED until counsel.
14. **Order (M8).** No Phase 2 code, vendoring import or sandbox key before this ADR and ADR-0038 are Accepted. Before acceptance: PLAN rows CMP-033, SEC-002 and CMP-004 are corrected to match, and references to PR #124 and #128 as open are replaced.
15. **Permissions and actions (L1).** The new records are in ADR-0039's zero-permission list and drift fingerprint. No Blueprint role and no agent can write, cancel, delete or import them. Rectify, resubmit and unit onboarding are built only after their action-policy rows exist, and are never agent-triggered.
16. **Hygiene and tests (L2 to L4).** No request or response body, XML or authorisation header is logged. Dependencies are hash-pinned and the import pins a full commit SHA; adapted code is reviewed as new code. Workers use a synchronised UTC clock and refuse to sign on excessive skew. The CMP-004 checklist gains negative tests: cross-tenant signing refused, restore rewind detected, edited row detected, XML injection rejected, wrong-environment key refused.
