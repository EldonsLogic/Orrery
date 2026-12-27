# Session log: cmp-047-second-review-1008

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes for the second security review of PR #1008 (Claude Sonnet 5.6, at `0f380b7e`, RULES 42 PASS): 2 Medium, 4 Low. Main is merged in. The tests for the behaviour changes were red on the old code first.

## Findings and fixes
- Medium 1, a draft in one market blocked a production row in every market with no way out: `remove_draft` lets a founder take a sandbox or test company off its draft, with a reason and an audit entry. The refusal of the production row is no longer marked permanent, and it names the market and what helps there.
- Medium 2, the rule for a missed canary window was not safe: it is out of the answer to question A in ADR-0152 and Q-971. It stands there as an open point with a recommendation, to be closed before a real store exists.
- Low 1: an older completed schedule gives no content that a person stopped later (rolled back, or held by staff). The review named the roll-back; the staff hold is the same hole.
- Low 2: ADR-0152 now says what the code does with a new accountant's schedule for the same version: new canary companies only. A test holds the two together.
- Low 3: the checks that must be part of the write stand in `ports.py` and in the row of CMP-054.
- Low 4: the comment of `session_ref` names the right file.

## Decisions
- One founder is enough for `remove_draft`. The pack rules ask for two people only for a change of the signed index.
- The missed window is not built. It is a part of question A, which the code refuses until the partner's yes.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same round for #1021 (the company's event for a removed draft), then Q-947 and Q-948.
