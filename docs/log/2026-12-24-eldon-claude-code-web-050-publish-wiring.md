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
- docs/PLAN.md (WEB-050 row), docs/open-questions.md (Q-990).

## Found by the checks
- CI failed now and then: a token id that begins with `-` or `_` was refused as a `ref` (PP-001), about one session in 32. The desk now writes `jti:` plus the id. `rollback_pin` and the scheduler in `packupgrade/` have the same check and need the same form before CMP-054 connects them (ADR-0150, known limits).
- Guard check on a copy: 43 guards of the desk, the step-up, the routes and the publisher were taken out one at a time. Seven had no test that noticed (some hidden by the token id failure), then three more; each now has one, and all 43 turn a test red. The 147 desk and publisher tests passed five times in a row.

## Review of #1014 at 132710ab3 (claude-sonnet-5-6: PASS, 1 Medium, 8 Low), all closed here
- M1: both signers now hear "published" at whichever step of the second one the first one lands. Two real threads, held at each of five steps, and 40 free races per run.
- L1: the publish entry names the draft. L2: `Actor` in `workflow.py` writes `jti:` for `publish`, `rollback_pin` and `apply_change`; `packupgrade/` is done in #1021. L3: the accountant is no founder under a second account, checked against every active founder. L5: the fingerprints of each evidence file, the base and the draft are on the screen, in both languages. L6: one set of limits, in the contract file, used by desk and browser. L8: a body that cannot be read leaves a note.
- L4 (a draft saved while its publish commits) and the rest of L3 (a switched-off founder account) are known limits in ADR-0150. L7: the preparation of drafts and the accountant's way into the screen are in the row and the PR text.
- The read log for `platform_admin` is built; the setting stays empty until the partner's yes.
- Checks: 484 `packpublish` and `packupgrade` tests passed; 23 new or changed guards taken out one at a time, each turns a test red.

## Partner's side read #1014 at 1ac18944a (2026-12-26, claude-sonnet-5-5: PASS, 1 Medium, 7 Low); answered 2026-12-26 by claude-opus-5-6
- M1: before the desk shows or answers "published" it compares the stored record with the draft: kind of change, review, evidence and list of changes. Another draft with the same version and content stays a draft on the screen and each act on it gets `PP-024`. A missing or unreadable record refuses (`PP-031`). `save_draft` refuses a second draft with the same version and content. Its tests were written first: 11 red before the change (with those of L3 and L4, 18).
- L1: a test pins `PP-041` for an error nobody planned, with an index that is not JSON. A roster that raises a plain error, as the review proposed, gives `PP-032` and was already tested.
- L2: the draft id is on the screen, in both languages. L3: each logged read has a key of its own (random, because a counter starts again with each process); one record read per published draft is noted at the port for CMP-054.
- L4: country, draft id, pack id and version have one form in the contract file; desk and browser are tested against it. L5: the README and `workflow.py` name the two calls whose `PP-031` can hide a write that landed.
- L6: `factory/text.ts` now goes by Unicode's list of characters drawn as nothing. It missed the soft hyphen, the Arabic letter mark, the Hangul fillers and the variation selectors, among others. Side effect: the footer check of the document templates uses the same list and refuses those too, also the invisible part of some emoji, until #1066 gives it a rule of its own.
- L7: Q-990 for the `platform_admin` question, Q-470 is as on main again; the ADR and the row name both reviewed heads; `routes.py` names item 8.
- #1095 (d801e05da) is merged in; both lists keep both sides' rows.
- Checks on the merged result: 510 `packpublish` and `packupgrade`, 1362 contract and 578 web tests (packs, factory, documents, console, accessibility) passed, types and lint clean; 23 guards of the desk and 13 of the web files taken out one at a time, each turns a test red (three had no test at first and got one).

## Decisions
- ADR-0150 (Proposed). `packs.view` as its own permission is Eldon's decision of 2026-12-04.
- Who besides the signers may read drafts: `platform_admin`, read only. Eldon's side: yes (general word, not point by point); partner: pending. Until then the code lets only signers read.

## Tokens or cost
Unknown.

## Next step
A look at the commits after 1ac18944a, Eldon's line-by-line read and the partner's yes. Then the partner's routes (ADR-0150 item 8) and CMP-054.
