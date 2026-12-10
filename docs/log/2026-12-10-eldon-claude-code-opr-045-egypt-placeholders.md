# Session log: opr-045-egypt-placeholders

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: OPR-045

## Summary
Eldon approved one new row, OPR-045 ("Yes, add it", 2026-12-10, over the 616-row cap for this row only). This session added it and built its service-side step in Eldon's Operate lane: before a model call, highly sensitive values are swapped for placeholders, and the real values are restored in the reply and in tool-call arguments. The step is not wired to any model call, and the Egypt market gate stays closed until the partner agrees to amend Q-881.

## Files touched
- docs/PLAN.md: new row OPR-045 (eldon, doing).
- services/operate/privacy/placeholder.py: new. `swap`, `restore`, `swap_value`, `restore_value` and the per-call `PlaceholderMap`, held in memory only. Its repr hides content, and pickling and copying refuse.
- services/operate/tests/privacy/test_privacy_placeholder.py: new, 34 tests. They use synthetic data in Arabic and English. They cover invented or altered placeholders, refusals when unsure, and that the map never shows its content. They also confirm no logging or network code, no call site, and that the Egypt gate is still closed.

## Decisions
- Eldon, 2026-12-10: only highly sensitive details are hidden (national id and passport numbers, bank details, salaries, legally sensitive categories). Names and ordinary business details pass through. This changes Q-881, so it needs the partner's agreement before anything is wired. Asked on the PR.
- Any leftover number of 8 or more digits, or any IBAN, is also swapped and then restored. Phone numbers are swapped too, which is conservative.

## Tokens or cost
Unknown.

## Next step
- Partner: agree or not to the Q-881 change on the PR; PLT-043 acceptance of placeholder items; PLT-010 Egypt-hosted endpoint.
- Then OPR-045 continues with an ADR amending ADR-0088, model-call 0.5.0 `placeholder` transform, and wiring in the chat runner behind the market gate.
- Security review by a different model; Tier 3 line-by-line by Eldon.
