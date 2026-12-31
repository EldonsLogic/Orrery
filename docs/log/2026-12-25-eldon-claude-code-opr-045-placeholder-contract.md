# Session log: opr-045-placeholder-contract

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045,OPR-004

## Summary
Stacked on PR #1004 (which stays as it is). The follow-ups of its two reviews in the redaction step (contract 0.6.1), as one commit. Then, as its own commit, the `placeholder` item of the model-call contract (0.7.0) with ADR-0160 (Proposed). PR #1053, draft.

## Files touched
- services/operate/runtime/redact.py: labels have the types of the schema, any visible mark separates digits, email look-up, line count left out when it does not fit, scan time
- services/operate/chat/service.py: a chat message id with a newline at its end is refused
- services/operate/tests/runtime/test_redact.py, tests/chat/test_chat.py
- contracts/model-call.md (0.6.1, then 0.7.0), contracts/README.md, docs/decisions/ADR-0088 (decision 8, dated)
- contracts/model-call.schema.json (0.7.0), contracts/examples/model-call-request-placeholder.json, contracts/tests/test_model_call_placeholder_contract.py
- services/operate/tests/runtime/test_placeholder_item.py; version lists in model_call_fake.py and its test; docstring of privacy/placeholder.py
- docs/decisions/ADR-0160 (new, Proposed), INDEX.md, ADR-0122 (dated pointer), docs/open-questions.md (Q-891, dated pointer), docs/PLAN.md (OPR-045, what is left)

## Decisions
- ADR-0088 decision 8 (still Proposed). The line count: Eldon's general word of 2026-12-24, the recommended option.
- Found while testing: the old email pattern needed 16 seconds for a decimal number of 60,000 digits in a tool result; fixed here, with a test.

- ADR-0160 (Proposed) asks both founders two questions; recommended: option A for the gateway, and up to C3. Until then a placeholder item is refused like any personal data.

- One schema clause (no `pd_none` on a placeholder item) did nothing: the older rule "parents and `pd_none` only with `redact`" refuses the same items. Deleted; the tests still cover the case.

## Checks
- Commit 1 on the old code: 24 new cases failed. On the new code: 290 passed (redaction step, chat, fake port, the gateway's redaction check). 37 of 37 guards taken out turned a test red.
- Commit 2 on the old schema: 33 cases failed. On the new one: 572 passed; one test needs a web file that the copy did not hold (GitHub runs it). 11 of 12 schema rules taken out turned a test red; the 12th is the deleted clause.

## Review round 1 (claude-sonnet-5-6 at d5fafb4c6: RULES 42 PASS, 1 Medium, 5 Low)
- Medium: the fake port answered a placeholder call where personal data may leave. It now refuses every 0.7.0 request until both founders accept ADR-0160, and the contract and the record say the same.
- Low 1: the redaction step and its check refuse a parent or flag named twice, and an item that is its own parent.
- Low 3: beside a placeholder item, the schema refuses a `redact` text with a square bracket, and the contract asks the gateway to verify every `redact` item of such a call.
- Low 2, 4, 5: ADR-0160 names the rules for the gateway's own check, says what only Operate can enforce, and says "changed no schema". The check of the law comes before a yes to a data class. Both questions stay open.
- Added to what is left: a sign for the user when a line count was left out, before the `redact` step is wired.
- Checks: 13 new cases failed on the old code, 327 passed on the new code, 8 of 8 guards taken out turned a test red.

## The contract words for PR 988 (PLT-011, on the coordinator's request)
- `contracts/model-call.md`: section 1 rule 4, section 5 (three cases of an unfinished charge), section 6 item 3 and section 8 say that the usage event is stored together with the cost and may be sent after the reply. Words only, inside 0.7.0; no schema change. Answer of Eldon's side on Eldon's general word, partner pending (in the 0.7.0 changes).
- Each sentence was compared with the code of PR 988 at 2b5efeacc8cc4a20a3ccbd200c44fe9037d3d67f, read only: the settle step of the router, the meter, migrations 0003 and 0004, both stores and their tests.
- Difference 1: the agreed text refuses a call whose event "cannot be confirmed as stored". The code answers a call when the event could not be stored and the meter then writes it directly. The contract says "neither stored nor written".
- Difference 2: the partner's comment says the code now has the event and alert of a charge made after the TTL without a reply. At that commit it does not (slice C1b), so that sentence of section 6 item 3 stays.
- `docs/open-questions.md`, Q-922 (owner: both): one sentence each for Low 2 and Low 7 of the review of PR 988.

## Tokens or cost
Unknown.

## Next step
- OPR-045: both founders answer ADR-0160; then the gateway acceptance (PLT-043, partner); then the wiring in Operate and the Egypt market gate; `actor_id` as memberRef once SEC-024 supplies it.
- Review of PR #1053 by a different model, with the RULES 42 security part.

## 2026-12-27: Eldon's answers written down, `main` joined
Tool and model: claude-code / claude-opus-5-6. ADR-0088 decision 8 (the line count) and `contracts/model-call.md` (the usage event and the cost) carry Eldon's answers of 2026-12-26; both are open for the partner, and case 2 of section 5 is open for Eldon. By hand in the merge: `docs/decisions/INDEX.md`, both sides' rows.
