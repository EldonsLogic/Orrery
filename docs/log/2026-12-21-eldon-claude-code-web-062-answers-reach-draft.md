# Session log: web-062-answers-reach-draft

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
The interview collected 34 answers and the local demo's draft used 8. The other 26 now go into the draft, or are named to the owner as waiting for a person.

## Files touched
- services/discovery/interview/apply_answers.py (new): applies limits, approver, terms, unit, size, VAT display and filing, Hijri display; removes optional parts the owner does not use, with their references
- services/discovery/tests/interview/test_apply_answers.py (new)
- services/studio/apphost.py, apphost_labels.json: the demo draft uses it; the closing message names the held answers
- services/studio/tests/test_apphost.py: two end-to-end tests
- services/discovery/README.md: one line

## Decisions
- Held for a person: "no" to credit notes, delivery notes, purchase orders, goods receipts or stock tracking (ledger and tax records depend on them), any e-invoicing environment but sandbox, free-text roles, warehouses and branch manager scope, an approver without the right to approve orders, and payment terms above the field's 180 days.
- When the owner is the only approver, the general manager loses the approve transitions and shortcuts.
- Defaults ("I don't know") are not applied: the template already holds them.

## Checks
- Tests written first and seen failing. services/discovery/tests/interview: 92 passed. services/studio/tests: 190 passed.
- Every mix of the six removable parts validates for all four countries; the owner review and the quote build for them.
- Not checked in a browser. The new Arabic line is unreviewed (ADR-0033).
- A review by a different model is owed.

## Tokens or cost
Unknown.

## Next step
WEB-062: connect a model to the interview's extraction port, so free-text answers can be read; show the owner's words beside each line of the draft.
