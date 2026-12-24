# Session log: web-050-publish-wiring

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-050

## Summary
The pack publishing screen now has a real server side in our lane (the staff desk on top of the CMP-038 publisher), a Proposed ADR with the exact shapes, and a real port that is off by default. The gateway routes are described for the partner.

## Files touched
- docs/decisions/ADR-0150-staff-desk-for-pack-publishing.md, INDEX.md: the decision, Proposed.
- contracts/pack-publish-routes.json, contracts/README.md: the routes and one worked example that Python and web tests both check.
- services/control-plane/packpublish/desk.py, stepup.py, routes.py: who may see, sign and publish; what a ticket is bound to; what a route hands over.
- services/control-plane/packpublish/workflow.py, errors.py, ports.py, fakes.py, README.md of the service: `check_publish`, `PP-041` for a commit without a clear answer, six new codes, ports for the draft store and the step-up.
- services/control-plane/tests/packpublish/test_desk.py, test_desk_failures.py, test_desk_contract.py, desk_support.py.
- web/app/src/packpublish/httpPort.ts and its test; types, model, port, fixture; the two screen files; `packs.view` in console/access.ts and the menu; texts in English and Arabic; one more screen in the accessibility run.
- docs/PLAN.md (WEB-050 row), docs/open-questions.md (Q-470).

## Found by the checks
- CI failed now and then: a token id that begins with `-` or `_` was refused as a `ref` (PP-001), about one session in 32. The desk now writes `jti:` plus the id. `rollback_pin` and the scheduler in `packupgrade/` have the same check and need the same form before CMP-054 connects them (ADR-0150, known limits).
- Guard check on a copy: 43 guards of the desk, the step-up, the routes and the publisher were taken out one at a time. Seven had no test that noticed (some hidden by the token id failure), then three more; each now has one, and all 43 turn a test red. The 147 desk and publisher tests passed five times in a row.

## Decisions
- ADR-0150 (Proposed). `packs.view` as its own permission is Eldon's decision of 2026-12-04.
- Open for Eldon: who besides the signers may read drafts. The code lets only signers read until he answers.

## Tokens or cost
Unknown.

## Next step
Security review of ADR-0150 with another model and Eldon's line-by-line read. Then the partner's routes (ADR-0150 item 8) and CMP-054.
