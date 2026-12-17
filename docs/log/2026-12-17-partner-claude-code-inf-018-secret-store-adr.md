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
