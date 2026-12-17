# Session log: inf-001-hosting-decision

Date: 2026-12-17
Author: partner
Tool and model: claude-code (Claude Opus 5.5, implementation sub-agent of the partner's coordinator thread)
Plan IDs: INF-001

## Summary
Recorded the partner's hosting choice as a Proposed decision record, ADR-0129 (Google Cloud primary, Azure for UAE tenants and as fallback, Egypt open), with the conditions that must be met before any real customer data.

## Partner's words (verbatim)
- 2026-12-17, about 15:00Z, relayed by the partner's coordinator thread: "hosting A"
- The card it answered (option A, as given in the coordinator's brief): Google Cloud primary (Dammam me-central2 for Saudi Arabia, Doha me-central1 for Qatar), Microsoft Azure as fallback and Azure UAE North for UAE tenants (Google has no UAE region), Egypt still open (Huawei Cairo or a local quote).
- "A" here is the coordinator's card of 2026-12-17, not option A of card 1 in `docs/architecture/hosting-shortlist.md` (which was Azure).
- Eldon has not reviewed or agreed to this record. His line-by-line review is pending.

## Files touched
- docs/decisions/ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md: new, Status Proposed.
- docs/decisions/INDEX.md: one row added for ADR-0129.
- docs/PLAN.md: INF-001 Item cell notes the Proposed record; status unchanged.
- docs/log/2026-12-17-partner-claude-code-inf-001-hosting-decision.md: this log.

## Decisions
- ADR-0129, Proposed. Not Accepted: needs Eldon's line-by-line review and a RULES 42 security review (ADR-0038 item 22). No cloud account, project, key or secret was created.
- UAE on Azure departs from the agreed Q-9/Q-129 rule (one major cloud, a local provider only where it has none); it is recorded as an open item for both founders, not decided.

## Tokens or cost
Unknown.

## Next step
- INF-001 is `done` in PLAN.md: a follow-up row (reopened or new) is needed for the RULES 42 security review and the ADR-0038 items 1 to 21 mapping before that work starts.
- Founder rulings: UAE hosting (Azure UAE North or a UAE local provider); Egypt (shortlist card 2).
- CMP-004: secp256k1 signing proof with Cloud HSM in Dammam, non-production project, sandbox keys only.
- Billing path for Dammam (LEG-010 is `done` in the plan; its remaining work is tracked outside the plan, so this condition has no plan row).
- Before acceptance, re-check Azure Saudi Arabia East and AWS Saudi availability and Microsoft's CST registration.
