# Session log: gov-088-market-tags

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: GOV-088

## Summary
Proposed ADR-0165: the remaining Saudi and UAE work leaves the Egypt and Qatar gate exits (tags, two splits into existing rows, one re-pointed dependency). The first push tagged two rows; this one covers the rest found by reading every row the gate check holds.

Market tag change: LEG-026, DSC-029, CMP-012, CMP-014, CMP-016, CMP-046, CMP-065, CMP-066, CMP-067, CMP-068, LEG-011 (ADR-0165)

## Files touched
- docs/decisions/ADR-0165-market-release-rows-saudi-uae.md: new, Proposed, approval open (renamed from the two-row draft before any merge)
- docs/decisions/INDEX.md: its row
- docs/PLAN.md: LEG-026, DSC-029, CMP-046, CMP-048, CMP-012, CMP-014, CMP-016, CMP-065 to CMP-068, LEG-011, LEG-022, ERP-041, CMP-020, DSC-026, DSC-034, PLT-006, DAT-007, the LEG-024 fold note
- docs/open-questions.md: Q-810 note, Q-813, Q-978, Q-979
- docs/compliance/real-data-and-live-posting-checklists.md: SA-RD0, AE-RD0, pointers to ERP-041
- scripts/tests/test_phase_exit_check.py: pinned tag set, one new test

## Decisions
- ADR-0165, Proposed; neither founder has accepted it. The partner's written yes for their rows is open.

## Found
- The guard refuses the tags while ADR-0165 is Proposed, so CI is red on the pull request until both founders accept it.
- CMP-046 is a partner row in progress; only the tag is proposed on it.

## Review
- Independent review at ed536f48 (claude-opus-5-6): 5 Medium, 5 Low; answered in one push after merging main. It found a duty lost in two places (marketing consent by recipient, UAE VAT on a prepayment), both now held.

- Partner-side review at d87dab13 (claude-opus-5-5): 3 Medium, 8 Low, no Blocker or High; answered in one push.

## Tokens or cost
Unknown.

## Next step
Both founders accept or refuse ADR-0165; the partner answers for their rows (GOV-088).
