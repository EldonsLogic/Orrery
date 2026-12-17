# Session log: inf-001-hosting-decision

Date: 2026-12-17
Author: partner
Tool and model: claude-code (Claude Opus 5.5, implementation sub-agent of the partner's coordinator thread)
Plan IDs: INF-001

## Summary
Recorded the partner's hosting choice as a Proposed decision record, ADR-0129 (Google Cloud primary, Azure for UAE tenants and as fallback, Egypt open), with the conditions that must be met before any real customer data.

## Partner's words (verbatim)
- 2026-12-17, relayed by the partner's coordinator thread: "hosting A"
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

## Fix round 1 (RULES 42 review, round 1: PASS, 0 Blocker, 0 High, 5 Medium)
- Model: Claude Opus 5.5 (implementation sub-agent). Sources re-read 2026-12-17: ZATCA VAT Implementing Regulations (Art. 66), Google Cloud KMS algorithms page, Google Dammam access page, Azure Key Vault and Managed HSM key pages, AWS health feed, 18 U.S.C. 2713 (Cornell).
- M1: condition heading now says "before any production secret or real customer data"; condition 1 records the reviewer's recommendation of a separate store ADR (ADR-0038 items 1 to 21 plus the eight criteria of secrets-management.md section 3; both founders confirm on acceptance) and says accepting ADR-0129 does not meet ADR-0038 item 22; Consequences say a follow-up plan row is required and INF-005 must depend on it. No plan row added here (PLAN.md is not in this task's paths); the coordinator raises it. The INDEX row still says "before real customer data"; its rewording is also left to the coordinator.
- M2: Decision item 5 states that ed25519 keys cannot be HSM-backed on Google (software level only) or Azure (not listed), with three options for the store ADR; no production ed25519 key until it decides.
- M3: Art. 66(3) quoted in full (terminal or access point wording); para 4(a) described as permissive, 4(b) noted; in-Kingdom storage marked as our planning default until counsel answers Q-863.
- M4: new condition 5 (founders decide per country, with counsel, on a second in-country location, an encrypted copy abroad, or written risk acceptance, before real customer data); AWS feed wording quoted.
- M5: Risks add provider and foreign-authority access (18 U.S.C. 2713 quoted), Google's Dammam controls (Assured Workloads, CNTXT-run EKM with Key Access Justifications, KSA Data Boundary), and the limit that external keys cannot hold secp256k1 or ed25519; Azure equivalents not researched.
- Also, in text already being edited: "able to sign Saudi e-invoices" changed to "lists the needed key type" (review L2). Other Lows untouched.
- Provider choice and Status (Proposed) unchanged.
- Coordinator 172 (Claude Opus 5.5): added plan row INF-018 (secret and key store ADR for the ADR-0129 providers, partner, G3, depends INF-001) and made INF-005 depend on it, as review Medium 1 asks; the row reaches main only with this PR.
