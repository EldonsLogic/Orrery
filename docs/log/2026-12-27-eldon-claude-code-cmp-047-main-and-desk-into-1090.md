# Session log: cmp-047-main-and-desk-into-1090

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
PR #1090 takes in main at `722989c3a`. The last commit adds main at `e20a5a057` (#1033, #1052); only the decision index clashed there, solved by `merge_bookkeeping.py`. #1050 is merged there, so the PR shows only its own change again. #1014 (the staff desk) is there too, and its rules met this PR's rules for the first time.

## The join (first commit)
- Event contract: `country_pack.pin_changed` is 0.12.0. Main is at 0.10.0, and 0.11.0 comes with PR #1098. 0.7.0, kept for this PR, stays unused.
- `packpublish`: the version pattern, the fixed references and `rollback_pin` from here; the desk, the bare token id (`jti:`), `get_record` and the draft store from main. `get_pin`, `commit_pin`, `PP-050` and `PP-051` are gone.
- `check_publish` (new in main) also asks whether both sign-offs are on record, as `publish` does.
- Token ids in this PR's tests take main's form. The roll-back tests of `test_publish.py` are gone with the old way back; their token cases are in `test_rollback_pin.py`.

## The desk (second commit)
- After the first sign-off, evidence and review stay fixed. The desk refuses other ones (`PP-023`) before it spends the ticket; a change that lands between the check and the signature is still refused.
- One `country_pack.sign_off` entry for each sign-off. It has every field of the two entries before: the desk's draft id and token id, and the publisher's evidence, review and request.
- A sign-off that the store does not count is not shown as one, and can be made again.
- The contract file and the web client know `PP-023` and `PP-026`, so the person reads their own sentence.
- ADR-0150 items 5 and 6 say so.

## The answer (third commit)
- ADR-0093 section 6: Eldon's answer of 2026-12-27, "Yes, rollout first". The two limits of a missed test window stay open for Eldon.

## Tests
- Control plane 3474, contracts 1441, event library 288, web unit tests 3680, web script tests 280: all passed. Web lint and types: OK. 31 contract schemas: OK.
- Ten desk tests of #1014 were red on the join. Eight of them expect the other rule now (the entry for the request in the trail, or `PP-023`); two pass as main has them, and one of these two now asks for every field of the entry.
- Eleven one-line breakages of the new code each turned a named test red. The web test was red without the two codes.

## Decisions and open questions
None new. Open for Eldon: the two limits of a missed test window. Neither founder has seen the desk change yet.

## Tokens or cost
Unknown.

## Next step
CMP-047: a fresh security review of this head with another model, then the partner's review.
