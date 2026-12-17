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
