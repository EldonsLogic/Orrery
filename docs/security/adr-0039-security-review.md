# Security review: ADR-0039 (Blueprint roles to engine roles, field levels and record scopes)

Status: final
Owner: partner
Reviewer: Claude Fable 5.2, same-family (Claude), different model from the authors (Claude Opus 5.5), 2026-12-02

Plan ID: SEC-028. Security review required by RULES 42 (docs/RULES.md line 63) and ADR-0035 Tier 3 for [ADR-0039](../decisions/ADR-0039-role-and-permission-mapping.md), which touches authorisation. "ADR line N" means ADR-0039 and "detail line N" means `docs/architecture/role-and-permission-mapping.md`, both at commit `27b9df9e`. Other files are cited by name and line at the same commit.

## Verdict
**ACCEPT WITH CONDITIONS.** 3 High, 9 Medium, 5 Low.

The direction is sound: adapter-owned roles, a fixed action table, deny on anything unmapped, and no agent on a human's engine user. No finding argues for another design. But the text cannot be accepted as it stands. It still describes the assignment store as it was before ADR-0060 was Accepted, it never states the one precondition that makes the mapping an enforcement layer, and record scope can fail open in cases it does not name. Each High is closed by a requirement, not a change of direction. The conditions are written as Decision items 11 to 24.

## Scope and method
Read in full: ADR-0039, its detail doc, ADR-0051, ADR-0060 and its review, ADR-0038, ADR-0040, ADR-0007, ADR-0027, ADR-0025, ADR-0035, `contracts/engine-mapping.md`, `sync-members.schema.json`, the `role` and `scope` definitions in `contracts/blueprint.schema.json`. Read in part (targeted search): ADR-0042, `contracts/engine-adapter.md` (4.2, 5.9, error tables, section 17), agent-least-privilege, action-policy-table, threat-model, threat-model-contracts, secrets-management, open-questions, PLAN, and the ERP-008 session logs.

This is a design review of a decision record. Nothing was tested and nothing here is a statement about running code. Every statement about engine behaviour is UNVERIFIED on the pinned version: no external source was consulted, and the ADR itself says so (ADR line 11, detail line 7). Legal points are UNVERIFIED until counsel reviews them.

## Findings

### High

**H1. The ADR is stale against Accepted ADR-0060 and restates a weaker store rule.** (ADR lines 36, 41, 48, 77; detail lines 14, 85, 175)
- Lines 36 and 77 and detail lines 14 and 175 still say Q-292 is open and that this ADR proposes to supersede ADR-0007 item 9. Q-292 is resolved (open-questions line 259) and ADR-0060 has already superseded item 9, with ten security conditions. Accepting ADR-0039 as written would add a second, later supersession with none of them.
- Line 41 and RM-002 allow a "cached role set" up to "its maximum age". ADR-0060 line 33 sets that age to 0 and bans lagging reads.
- Line 36 puts "agent-grant assignments" in the store. ADR-0060 line 38 moves member roles only; agent grants need their own writer rules.
- Line 48 has `apply` request "a full assignment snapshot ... with a newly allocated monotonic `syncVersion`". This is not stale: ADR-0060 line 23 confirms that boundary. But ADR-0060 line 31 allocates a version in the same transaction as the write it describes, and line 29 lets one write service change the store. A version issued with no assignment write, and who may ask for it, is a tension inside ADR-0060 that SEC-024 must settle; ADR-0039 should not pre-empt it. The sentence also reads as the adapter calling the store. The contract lets only `control_plane` and `identity` call `sync_members` (engine-adapter.md line 50), and an engine-side worker shared by a pool (ADR-0038 line 27) should hold no credential for member assignments.
- The snapshot check of ADR-0060 line 31 (signature or MAC over tenant, version and content hash) is absent from item 8, RM-020 and every DENY case.
- Conditions: items 11 and 12.

**H2. The mapping is an enforcement layer only if the engine evaluates every call as the principal, and no Decision item says so.** (ADR lines 20, 63; no item)
- Line 20 calls the engine-side mapping "a second, independent check". That holds only where the adapter's data path uses the engine's permission-checked calls under the shadow or agent user. Threat T36 is still "gap" (threat-model line 178) and the contract says impersonation is UNVERIFIED (engine-adapter.md line 457).
- The engine has calls that skip permission checks: explicit ignore-permission flags, the unchecked list call, raw database reads, whitelisted server methods that do their own lookups, and background jobs that run as the system user (UNVERIFIED on the pinned version). Any tool path built on these returns data the role may not see, and the fingerprint would still match.
- How the gateway acts as a user with no password and no API key (`S09`) is not described. The identity the adapter itself runs as is not named.
- Condition: item 13.

**H3. Record scope can fail open in cases the ADR does not name, and scope has no bench gate.** (ADR lines 26 to 32; detail lines 23, 44, 127, 150)
- `$defs.scope` in `contracts/blueprint.schema.json` requires `values` for branch, warehouse and department but sets no minimum length. A scoped role with `values: []` writes zero user-permission rows. In the engine, no row means no restriction (UNVERIFIED). The result is company-wide access for a role the Blueprint calls scoped.
- A record whose location link is empty is visible to every scoped user unless the engine's strict user-permission setting is on (UNVERIFIED). The ADR does not set or fingerprint that setting.
- A link field can be flagged to ignore user permissions, and links inside child tables may not be checked (UNVERIFIED). DENY-35 checks that a link field exists, not that it restricts.
- Report, print and masked writes are gated on bench results (RM-018). Location scope is not gated at all, although line 11 says engine behaviour is unverified. ADR-0051 line 27 gives location-scoped roles no rules until user permissions exist; ADR-0039 does not say that narrowing stays until DENY-16, DENY-34, DENY-35 and DENY-39 pass. `own_records` is already built with `if_owner` and has partial bench evidence (ADR-0051 lines 27, 37); DENY-17 is not recorded as passed.
- Condition: item 14.

### Medium

**M1. Three texts disagree on built-in roles, and the allowlist does not exist.** (ADR line 23; detail lines 87, 88, 148; ADR-0051 line 32)
- RM-004 says no built-in role is ever "edited". RM-005 and DENY-37 say automatic roles are "stripped" before `ready`. ADR-0051 line 32 reads RM-004 as "built-in roles keep exactly what they had" and copies their standard rules to custom rules. An implementer cannot satisfy all three.
- The "explicit reviewed minimal allowlist" carries the whole exception and has no location, owner, review rule or entry format.
- The protected types are a list of examples ("including"). The safe rule is the reverse: automatic roles hold nothing on any document type except the allowlist.
- Condition: item 15.

**M2. Engine users that are not members are never named, yet drift "disables unmanaged enabled users".** (ADR lines 39, 49; detail lines 71, 79, 94)
- The engine's own administrator and guest users, the adapter's identity and the `S09` identity exist on every site. The ADR lists none of them as expected. Either drift repair disables or strips one (losing the break-glass path of ADR-0038 line 28 and ADR-0040 line 22), or an unwritten exemption list appears in code. An unwritten exemption is where an attacker's user hides.
- Condition: item 16.

**M3. The fingerprint misses several ways to gain access without a role change.** (ADR line 49; detail lines 66 to 72)
- Not covered: a password, API key or secret set on a shadow or agent user (ADR-0007 item 11 forbids them, nothing detects them); per-document share rows, which grant access outside role rules; the strict user-permission setting and ignore flags from H3; field properties other than the level (hidden, read-only); role profiles; server scripts and permission hooks (all UNVERIFIED as engine features).
- Condition: item 17.

**M4. Drift is measured by the party being checked.** (ADR lines 36, 49; detail lines 74, 79; ADR-0040 line 27)
- Line 36 says drift checks "must never compare the engine with itself", but "the adapter alerts, removes ... restores and re-checks". If the adapter in the tenant's bench pool reads the state, hashes it and compares it, a compromised site or pool worker reports a match.
- ADR-0040 line 27 "stores a baseline" while detail line 74 computes the expected value each time. A stored snapshot of a site that was wrong at provisioning would make the error permanent.
- Condition: item 18.

**M5. Automatic restore is a permission grant with no human, justified by reading an Accepted ADR from a Proposed one.** (ADR lines 49, 77; detail line 79; ADR-0027 line 11)
- ADR-0027 puts "permission or role changes" under the human floor. Line 77 says this ADR "clarifies" ADR-0027 so that restoring a layout is not a grant. ADR-0027 is Accepted and owned by Eldon; a Proposed ADR in another lane cannot settle its meaning.
- Restore widens access. It is safe only if the target is exactly the layout a human approved: the applied Blueprint revision and a store snapshot at a verified `syncVersion` (ADR-0060 line 34: a widening change is not usable until its sync is verified).
- Condition: item 19.

**M6. The fence has no stated enforcement point, and `recovery_required` can be triggered at will.** (ADR lines 43, 46, 49; detail line 175)
- `recovery_required` is enforced by the gateway (line 43, RM-012). The reconciliation fence of line 46 names no enforcer. Either way, engine paths not behind the gateway (background jobs, agent principals, a gateway defect) are not covered.
- Two mismatches block the tenant. An engine upgrade or app install that changes built-in rules would trip every site in a pool at once. A check that often blocks tenants gets switched off.
- ADR-0042 lines 46 to 48 run signing and outbox workers for invoices already submitted, with a 24-hour reporting duty (ADR-0042 line 112). Whether a fenced site still sends them is not said.
- Condition: item 20.

**M7. "Draft-only" has no stated mechanism, and an agent may edit drafts it did not create.** (ADR line 53; detail lines 32, 96, 147, 157)
- Engine permission rules carry no condition on document status (UNVERIFIED). The ADR does not say what enforces `docstatus == 0`.
- With write on a draft-capable entity, an agent can change any draft, including one a human has reviewed and is about to submit. The human then submits content they did not read. Approvals are bound to the data revision (ADR-0027 line 15), but an engine submit is not.
- Condition: item 21.

**M8. The agent kill path depends on the engine being reachable, and ALP-022 is cited for more than it says.** (ADR line 55; agent-least-privilege line 214)
- Line 55 makes revocation report complete only after the engine user is disabled. If the site is down, revocation cannot complete. ALP-022 only requires the grant version to increase durably. ADR-0060 line 32 states the right rule for the store: revoking must not depend on it.
- Condition: item 22.

**M9. Gating gaps in the action table.** (ADR line 24; detail lines 30, 37, 125, 133)
- Export is granted ungated. DENY-14 tests hidden fields on form, list, report and API, not export. DENY-22 tests export but gates only report and print.
- No DENY covers filtering, sorting or grouping on a hidden field, which leaks its value without showing it.
- Condition: item 23.

### Low

**L1. Contract gaps not listed in line 71.** `scope_conflict` is not a contract error code (engine-adapter.md lines 98, 182, 183). The schema has no field for the snapshot signature. Line 56 binds `S09` to `human` and `agent` only, so `support` principals have no binding; the binding exists only in the ADR-0038 detail doc (secrets-management lines 22, 152), not in ADR-0038's Decision. Condition: item 24.

**L2. "No code until this is reviewed and accepted" (line 7) is no longer true.** ADR-0051 (also Proposed) implements items 1 to 3 in narrowed form and its tests are in the repo (`test_sec_022_bpl_032_roles.py`). ADR-0051 lines 7 and 24 say it narrows ADR-0039 until the gates pass. ADR-0039 never mentions ADR-0051, so a reader of ADR-0039 alone would build the full table. Condition: item 24.

**L3. Compliance records are not in the protected list.** ADR-0042 adds a submission table, a hash-chain table and unit records in the engine database (lines 46 to 50). Line 23 does not name them. No managed, agent or automatic role should hold any right on them. Condition: item 15.

**L4. Open decisions D-1, D-3 and D-5 are security parameters.** (detail lines 164 to 168) D-2 is already fixed at 0 by ADR-0060. An hourly check (D-1) leaves up to an hour for a hand-granted administrator role. Condition: item 24.

**L5. Re-enabling a role "restores rules cleanly" from an unnamed source.** (ADR line 45) It must be the target Blueprint only, never rules kept from before the disable. Condition: item 24.

## Cross-ADR conflicts
| With | Conflict | Finding |
|---|---|---|
| ADR-0060 (Accepted) | Supersession, cache age, agent grants in the store, version allocation, snapshot check | H1 |
| ADR-0051 (Proposed) | Built-in rules kept or stripped; narrowed grants against the full table; code before acceptance | M1, H3, L2 |
| ADR-0040 | "Regional provisioning assignment store" (line 36) beside control-plane database and `S22` (ADR-0040 line 17), while ADR-0060 line 29 gives `S22` and provisioning no write access except the first owner; stored baseline (line 27); administrator login off (line 22) against drift repair | H1, M4, M2 |
| ADR-0038 | `S09` binding by kind is in the detail doc only and omits `support`; break-glass administrator session against "disable unmanaged users" | L1, M2 |
| ADR-0042 | Fence against the signing and outbox workers; compliance tables unprotected | M6, L3 |
| ADR-0027 (Accepted) | Restore read as "not a grant" | M5 |

## The four hold questions
| Q | Answer |
|---|---|
| Q1 | Partly, until now. PR #129 had design reviews by Opus and Gemini 4 Hydrogen, and the text was then amended by Gemini and GPT sessions (docs/log/2026-11-18-partner-antigravity-erp-008-review-amendments.md line 9; 2026-11-19-partner-codex-erp-008-review-followup.md). No security review was recorded; the 2026-11-19 log (line 24) still asks for one. This file is that review, on the ADR-0060 precedent. A non-Claude check of the amended text is advisable, not required by RULES 42. Eldon's Tier 3 line-by-line review is separate and still open (ADR line 5). |
| Q2 | Does not apply to ADR-0039. Not assessed here. |
| Q3 | Does not apply to ADR-0039. Seen in passing: ADR-0042 line 100 still lists its preconditions as open. |
| Q4 | Not for acceptance, yes for code. ADR-0060 line 38 gates code that reads or writes the store, not the acceptance of ADR-0039. Items 1 to 6 do not need the store. Items 4, 7, 8, 9 and 10 state store behaviour that SEC-024 (PLAN line 433, todo, Eldon) will design, so they must defer to it (item 11). Unclear and for the founders: ERP-008 (PLAN line 167, partner, G1) would then wait on SEC-024 and GOV-065 (Eldon, G1), which ADR-0025 forbids as a plan dependency in the same gate. This needs an open-questions entry; I did not choose a reading. |

## Residual risk after the conditions
- The engine layer never intersects an agent with the calling human (line 54). A gateway defect gives an agent its full grant. This is stated honestly and remains.
- Field masking and scope rest on engine behaviour that is still unproven. Until the bench cases pass, the mapping is a design.
- Anyone with database or administrator access to a site can change permissions between checks. Detection is bounded by the D-1 interval.

## What this review does not cover
ADR-0038, ADR-0040 and ADR-0042 themselves (ADR-0042 was read in part only); ADR-0051's item 3 allowlist logic and its code; the store's design (SEC-024); the contract changes; any code or bench run; Q2 and Q3. Not read: access-policy, hosting-rules, data-classification, the ADR-0040 detail doc (`tenant-provisioning.md`), and the PR #129, #277 and #443 threads.

## Conditions to write into ADR-0039
11. **ADR-0060 wins.** Assignments live as ADR-0060 says. This ADR supersedes nothing in ADR-0007. Lines 36 and 77 and detail lines 14 and 175 are reworded to cite ADR-0060. Where this ADR and ADR-0060 or the store's design ADR (SEC-024) differ, they win. No role set is cached (maximum age 0). Agent grants and support principals enter the store only under ADR-0060 item 15.
12. **Snapshots.** The adapter never calls the assignment store for member roles and holds no credential that reads or writes them. The control plane orchestrates `apply`, obtains the snapshot and calls `sync_members`. The adapter verifies the snapshot's binding to tenant, `syncVersion` and content hash (ADR-0060 item 8) and refuses on failure with no change. How a version is issued for a role-touching apply with no assignment write is decided in SEC-024. Where the adapter re-checks agent grant state and the kill flag (ALP-023, ALP-036), the source and its credential are named in the contract follow-up: read-only and bound to one tenant.
13. **Evaluate as the principal.** Every adapter read and write of tenant data runs as the shadow, agent or support user through permission-checked engine calls. Calls that skip permission checks, raw database access and system-user execution are banned on tenant data paths, enforced by a static check in CI and by denied-case tests on every tool route. The impersonation mechanism (`S09`) and the adapter's own engine identity are specified and reviewed before any role is granted on a live site.
14. **Scope fails closed.** A branch, warehouse or department scope with no values, or a holder with zero user-permission rows for a scoped role, rejects at plan and at sync. Strict user permissions are on, and that setting and every ignore flag on mapped link fields are in the fingerprint. Child-table links are tested. Branch, warehouse and department roles keep no rules (ADR-0051 item 3) until DENY-16, 34, 35 and 39 and new cases for empty values and empty link fields pass on the bench. `own_records` stays as ADR-0051 built it, and DENY-17 is run on the bench before a live tenant uses it.
15. **Automatic roles: default deny.** Automatic and built-in roles attached to engine users (item 1) hold no permission on any document type except a versioned allowlist kept in the repo, each entry with a reason, read-only unless justified, reviewed by a different model or founder. RM-004 is reworded: the adapter never grants or assigns a built-in role and changes its rules only to remove access. ADR-0051 item 3 "built-in rules kept" is amended to match. Compliance tables (ADR-0042) are protected subjects for every managed and agent role.
16. **Expected principals.** The fingerprint names every engine user that may exist besides members, agents and support, with the exact roles, enabled state and login state of each. There is no exemption outside that list. Drift repair never touches those users except to restore the listed state.
17. **Fingerprint coverage.** The fingerprint also covers: credentials on any engine user (none expected), document share rows (none expected), permission-relevant system settings, hidden and read-only field properties, role profiles, and server scripts or permission hooks on mapped types.
18. **Independent comparison.** The expected value is computed, and the comparison made, outside the tenant site and its bench pool, from the applied Blueprint, the mapping, the allowlist and a verified store snapshot. A stored baseline is a record of the last verified value, never the thing compared against.
19. **Restore.** Automatic restore removes extra access without approval. It adds access only up to the layout of the applied, human-approved Blueprint revision and a verified snapshot, writes an audit record, and never runs after a store or site restore (ADR-0060 item 8). This reading of ADR-0027 takes effect only when Eldon confirms it in writing; until then a restore that adds access needs human approval.
20. **Fence.** The fence and `recovery_required` are enforced at the gateway and in the adapter, and cover agent principals and background jobs that act on tenant data. The design lists every path that does not pass the gateway and says for each whether a fence blocks it. Whether the ADR-0042 signing and outbox workers keep running on a fenced or `recovery_required` site is a founder decision, recorded before either ADR is implemented. Engine upgrades and app installs run under a fence and end with a recomputed expected value, so they do not count as drift.
21. **Agent drafts.** The mechanism that limits agents to `docstatus == 0` is named and bench-tested. Agent rules carry the owner-only flag, so an agent changes only drafts it created, or a human's submit is bound to the revision that human reviewed.
22. **Kill does not depend on the engine.** Revocation, expiry and kill take effect at the gateway when the grant version or kill flag commits (ALP-022, ALP-036). Disabling the engine user starts at once. If it fails, the principal stays denied, the mismatch is drift, and the tenant is fenced if the access cannot be removed.
23. **Gates.** Export is withheld on masked or scoped entities until bench cases for export pass. New denied cases cover filter, sort and group-by on hidden fields. A failed gate keeps the permission off.
24. **Order and housekeeping.** Until every bench gate passes, the narrower of ADR-0051 and this ADR applies. The contract follow-up also adds `scope_conflict`, the snapshot binding and an `S09` binding for `support`. A re-enabled role takes its rules from the target Blueprint only. D-1, D-3 and D-5 are decided by a founder before implementation; D-2 is 0 (ADR-0060 item 10).
