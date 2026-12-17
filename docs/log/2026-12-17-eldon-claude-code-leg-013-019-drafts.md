# Session log: leg-013-019-drafts

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: LEG-013,LEG-019

## Summary
Eldon typed in chat (2026-12-17): close the held rows, get the answers by research and drafting, no counsel or outside person contacted. Two researcher subagents (Sonnet) read official sources; this session drafted the anonymised-reuse clause (LEG-013) and a research record mapping the existing LEG-019 checklist to primary sources, and kept both rows `doing` after the partner review (round 1, 13 findings). No new rows. DAT-008 and all code unchanged.

## Delegated tasks
- researcher (Sonnet): anonymisation in the Saudi, UAE, Egyptian and Qatari laws. Result: SDAIA guide and anonymisation guideline opened; Saudi Implementing Regulations, UAE law, Egypt Executive Regulations not reachable (UNVERIFIED in the draft).
- researcher (Sonnet): legal basis, processor terms, retention, breach, transfer, e-invoice sandbox and production. Result: Saudi PDPL, Egypt Law 151/2020 (translation), ZATCA manual, ETA hosts, UAE MD 244/2025 opened; UAE and Qatar article texts UNVERIFIED.

## Rows (kept open)
- LEG-013: depends on LEG-010 (done). Closing it would not unblock GTM-005 (GTM-003 is still todo); only DAT-008 becomes ready, and it stays gated on counsel review of the clause. Open founder action: counsel review and an Arabic text of the clause, and the rest of the contract template, before GTM-005 signs; tracked outside the plan.
- LEG-019: depends on CMP-001 (done). The checklist itself was merged earlier; RD1 and every Lawyer row still need counsel's signature before first real data (open item O2), tracked outside the plan.

## Files touched
- docs/legal/leg-013-anonymised-reuse-clause.md: new, draft clause, limits L1 to L10 with sources.
- docs/compliance/leg-019-source-record.md: new, research record mapped to existing checklist rows.
- docs/PLAN.md: LEG-013 and LEG-019 `doing` with notes on what is missing.
- docs/log/2026-12-17-eldon-claude-code-leg-013-019-drafts.md: this log.

## Decisions
- Rows stay `doing`; the GOV-020 exception does not cover a customer contract or a compliance checklist. The Saudi anonymisation standard is applied in all four markets in the draft (limit L5, our own rule).

## Tokens or cost
Unknown.

## Next step
Eldon merges this PR after the partner's review (PLAN.md is shared). Counsel review before GTM-005 and before first real data is tracked outside the plan.
