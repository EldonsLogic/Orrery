# Session log: inf-018-secret-store-adr

Date: 2026-12-17
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: INF-018

## Summary
Builder sub-agent drafted ADR-0131 (Proposed, Tier 3), the store ADR that ADR-0038 item 22 and ADR-0129 condition 1 require. It covers Google Cloud KMS with regional Secret Manager (Dammam, Doha) and Azure Key Vault Premium (UAE North). It maps ADR-0038 items 1 to 21 and the eight store criteria, with provider claims cited from docs read 2026-12-17 or marked UNVERIFIED. It also covers the ed25519 limit, provider-access controls and the limits on the signer enforced outside it.

## Files touched
- docs/decisions/ADR-0131-secret-and-key-store-google-cloud-kms-and-azure-key-vault.md: new ADR (Proposed).
- docs/log/2026-12-17-partner-claude-code-inf-018-secret-store-adr.md: this log.

## Decisions
- None taken. ADR-0131 is Proposed. Six founder questions (FQ1 to FQ6) are listed in it. ADR-0038 items 12, 15 and 6 (provider break-glass) stay open.
- Not edited: INDEX.md, PLAN.md, ADR-0038, ADR-0129 and secrets-management.md. The coordinator adds the INDEX.md line.

## Tokens or cost
Not measured. Two advisor calls.

## Next step
- INF-018: RULES 42 security review of ADR-0131 by a different model or founder, then Eldon's Tier 3 line-by-line.
- Founder answers FQ1 to FQ6.
- CMP-004 proves secp256k1 signing at HSM in me-central2, including lower-S acceptance.

## Fix round 1
Fixer sub-agent (Opus 5.5) fixed the round-1 RULES 42 review of PR #816 by Claude Fable 5.2 (H1, H2, M1 to M6, L1 to L6) in ADR-0131 only.
- H2 agreed: the compiled-artifact signature covers only the `contentHash` string (`contracts/compiled-artifact.schema.json:89`), so option (a) sends no tenant content across regions; (b) is now argued on HSM backing alone. The raw-payload point is kept for ADR-0068's grant key (`S24`), whose payload holds tenant identifiers.
- H1: new section 5.5 lists the bypass paths (signer impersonation, onboarding, cross-tenant grants, unlisted root roles) with controls; a separate key-provisioning job is proposed; "provider-enforced" wording is softened.
- New section 8 covers fail-closed behaviour; sections 6 and 7 cover region loss for every KMS key, the export job (open), the two-person destroy and post-restore reconciliation, and the 45-day window.
- Provider facts re-read 2026-12-17: IAM deny overview, KMS REST reference, Logging default settings, KMS destroy page, KMS roles, Azure security built-in roles, Secret Manager CMEK. Which permissions can be denied was not re-read and is marked UNVERIFIED.
- Correction (L6): the "Files touched" and "Decisions" sections above are wrong. This PR also edits `docs/PLAN.md` (INF-018 row set to doing) and `docs/decisions/INDEX.md` (ADR-0131 line).
- No founder question decided. Advisor calls in this round: 2.

## Fix round 2
Fixer sub-agent (Opus 5.5) fixed the round-2 fix-check of PR #816 by Claude Fable 5.2 (N1 to N4) in ADR-0131 only.
- N1: the excess-sign alert no longer disables the `Z1` key on its own. A disabled key is a permanent error under ADR-0042 item 7 (terminal `SIGN_FAILED`), so the incident lead confirms first and a named key-disable identity (root, break-glass) acts. The count now allows for known retries. Section 8 splits temporary failures (`PENDING_SIGN`, retry) from a disabled key (`SIGN_FAILED`), and KAJ refusal is classed as temporary. A "held" state is a follow-up for ADR-0042's owner.
- N2: one identity mode is chosen: direct workload identity, with no IAM service account for signers. Google lists KMS and Secret Manager with no known limits for federated identities. The token-mint deny keeps no signer exception. The fallback to impersonation mode is written down as a change to the ADR.
- N3: Google's list of deniable permissions was re-read. The delegation permissions and the MAC permissions (`useToSignMac`, `useToVerifyMac`) cannot be denied. The earlier "deny MAC" claim was wrong and affects `S25` and `S29`. The control for them is now grant-side (custom admin role, IAM-change alert, reconciliation). The permissions that are listed are marked "listed, not tested". Group exceptions are confirmed from Google's example. The namespace exception in deny policies is UNVERIFIED, with a fallback.
- N4: `S10b` wrapped DEKs are proposed to live only in regional Secret Manager under the tenant path. Destroying them is deniable and goes through the same destroy job. Any other copy of a wrapped DEK defeats crypto-shredding, so the export job excludes them, with a follow-up for data-retention.md section 8.
- New sources G25 to G27, accessed 2026-12-17. No founder question decided. Advisor calls in this round: 2.
- Found by the fixer's own check and fixed: a deny policy rejected over the `namespace/` identifier would fail open, so SEC-004 must show that a non-signer test principal is denied. Deny exceptions name callers, not target accounts; a node-pool `actAs` need is UNVERIFIED. The `S10b` destroy deny is scoped through a separate per-region project, so `S27` rotation is not blocked. The signer makes no internal KMS retries.

## Fix round 3
Partner allowed one more fix round limited to Eldon's three open Highs from his review of 2026-12-17 (Claude Opus 5.5). Fixer sub-agent (Opus 5.5) edited ADR-0131 only.
- N-H1 (key-use log can be switched off or rerouted): 5.3 adds a deficit alert (recorded attempt with no KMS entry, with a log-delay margin and a per-window canary sign), Data Access logging set on each region folder with no exempted principals (a project cannot disable it), a folder deny on sink, exclusion and bucket changes except a break-glass logging-admin group, a grant-side control and alert for the non-deniable logging-settings change, locked retention on the in-region bucket and the Azure diagnostic-setting parallel (UNVERIFIED). Section 1 and the section 8 row point to it.
- N-H2 (identity-plane admins missing from root): 5.4 adds the Cloud Identity or Workspace super admin, the Groups admin (UNVERIFIED), the Entra Global Administrator (elevate access) and the Organization Policy administrator (role name UNVERIFIED), each with how it is bound.
- D-H1 ("no standing identity" vs the root list): 5.4 now says no standing human holds a root role; the key-provisioning job and the signer deploy pipeline are standing root workload identities, bounded by scope and conditions, and counted in residual risk 4 (Consequences). Item 14's row updated to match.
- New sources G28, G29 and A16, accessed 2026-12-18; G7 and the logging, orgpolicy and resource-manager rows of G25 re-read 2026-12-18.
- Not addressed by the partner's word: Eldon's Mediums (D2-M1, D2-M2, D-M2, D-M3, N-M1 to N-M5) and Lows (N-L1 to N-L6, D-L1, D-L3, D2-L1 to D2-L3) and Fable round-3 Lows. No founder question decided. Advisor calls in this round: 2.

## Fix round 4
Partner allowed this round on 2026-12-18 for the four fixes in Eldon's line-by-line review at `fe96bd2b` (items 1, 2, 4, 5). Fixer sub-agent (Opus 5.5) edited ADR-0131 only; the ADR stays Proposed.
- Item 1 (Fable F-M2): 5.3 adds that the audit-store project sits under the region folder with a lien; `projects.delete` and `projects.updateLiens` are denied to all but the break-glass logging-admin group (both listed as deniable on Google's page, re-read 2026-12-18, not tested); lien removal is root and break-glass; lien and project-delete calls alert both founders (log source UNVERIFIED).
- Item 2 (D2-M1, N3-M2): the 5.4 root list adds the signer cluster's administrators and the GKE IAM roles that grant Kubernetes access (`container.admin`, `container.developer`; `container.clusterAdmin` treated as root, reach UNVERIFIED) and "any role that can assign these roles"; the alert line now names Kubernetes RBAC and service-account changes in the signer namespace; 5.5 calls cluster admin root and break-glass.
- Item 4 (D2-M2): proposed choice: the key-provisioning job creates each tenant's signer Kubernetes service account (create only, no pod, token or role-binding right), because it already runs per tenant at onboarding while the deploy pipeline runs only from a release; 5.4 and 5.5 say so.
- Item 5 (N3-M1, N3-L1): sealed break-glass accounts follow ADR-0038 item 6(b) to (d) (one-hour session, credential changed after each use); "held by no standing human" is now "used by no human day to day" in 5.4 and items 6 and 14 of the ADR-0038 table.
- New sources G30 and G31, accessed 2026-12-18. Nothing else changed; the accepted open items stay open. No founder question decided. Advisor calls in this round: 2.

## Fix round 5
Partner allowed this last round on 2026-12-19, for the points in Eldon's line-by-line review at `adae181e` only (items 2, 5, 6, 7). Fixer sub-agent (Opus 5.5) edited ADR-0131 only; the ADR stays Proposed.
- Item 2: the signer-cluster part of the 5.4 root list is defined by capability (run code or obtain a token as a signer service account, directly or indirectly), with Eldon's examples, including `roles/container.editor` and the basic roles. `nodes/proxy` is one example added by the fixer, from the Kubernetes page. The forced-rotation job's identity is root.
- Count: three standing root workload identities (was two); the third is the forced-rotation job, whose identity and bounds are fixed, and the count confirmed, when FQ6 picks its mechanism. Same count in 5.4, item 14 of the ADR-0038 table (item 7) and Consequences.
- Item 5: the alert line adds cluster-scoped RBAC and admission-webhook changes. That webhook changes reach the Admin Activity log is UNVERIFIED.
- Item 6 (accepted): two follow-ups for INF-002 and SEC-004 recorded in "Proposed follow-ups".
- New sources G32, G33 and K1, accessed 2026-12-19. Nothing tested against a cloud. No founder question decided. Advisor calls in this round: 2.
- The branch conflicts with main in `docs/decisions/INDEX.md`; not merged in this round.
