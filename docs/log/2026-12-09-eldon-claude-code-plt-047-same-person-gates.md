# Session log: plt-047-same-person-gates

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-047

## Summary
Same-person check at the two staff approval gates (PR #473 round 3, ADR-0085 go-live condition): the review-queue claim, decision and hold release and the feature-flag approval now ask identity at decision time whether the approver may be the same human as the requester or a party, and refuse, failing closed on any lookup error. The review queue's hold and evidence routes serve service tokens by an explicit rule. Tier 3.

## Files touched
- services/control-plane/identity/service.py: `same_human_as_any(staff_id, others)` (link group both directions and chains, shared verified channel, linked customer person; IDN-071 `link_lookup_failed` on any error, bad input or dangling record); `_human_group` behind `_link_group`.
- services/control-plane/reviewqueue/queue.py: `_same_human` at claim, decide and clear_hold (RQ-007 `same_person` or `link_lookup`); `_reviewer` service-token rule: kind `service` only on `hold_item` (`hold_issuer`) and the evidence routes (`evidence_reader`), never with a step-up, roles must stay inside identity `SERVICE_ROLES`, account kind must match the token; all other routes refuse a service token (RQ-003 `kind`).
- services/control-plane/featureflags/admin.py, store.py: approval refuses an approver who is the same human as the proposer or the targeted user (FLG-012), checked inside `take_proposal` before removal, so the proposal is not burned; a lookup error refuses too.
- services/control-plane/tests/identity/test_plt047.py, tests/reviewqueue/test_rq_plt047.py, tests/featureflags/test_flags_plt047.py: 32 new tests, written first and failing before the change.
- docs/PLAN.md: PLT-047 done.

## Decisions
- No new ADR: ADR-0085 already names PLT-047 as the go-live condition; this implements it. The service-token rule follows Q-490 and the service roles of Q-482 (`evidence_reader`, `hold_issuer` only; no human decision by a service). Q-482's rule for a human `hold_item` (staff reviewer with step-up, never the author) is not implemented here: the code takes a human hold with `hold_issuer` only (corrected after the partner review, Low 6).
- An id with neither a staff nor a person record (agent ids, external refs) is not a match in identity; the gates still compare ids themselves.

## Tokens or cost
Unknown.

## Next step
PLT-048 (staff change apply recovery), stacked on this branch. Follow-ups for the PR body: services/control-plane/README.md (outside this row's paths) should name the new rules; Q-482's step-up for a human `hold_item` is not part of this row.

## Review fixes (Eldon line-by-line on #629 at 09e34b18)
- Item 1 (Medium): the linked customer persons' verified channels join the group's channels; a linked person with no record fails closed (IDN-071). Tests both directions plus the missing record.
- Item 2: the flag gate refuses a proposer with no staff row; the queue keeps non-record ids as a named residual in its docstring.
- Item 3: `take_proposal` refuses when no same-person check is given (FLG-012). Item 4: store docstring states the real-store order. Item 5: expiry is checked first (FLG-015 for everyone). Item 6: the denial carries `reason` `same_person` or `link_lookup`. Item 8: a human token without MFA is recorded as `mfa`. Item 11: tests for a non-bool identity answer at both gates and for an agent-kind claim at the queue.

## Review fixes (partner review on #629 at fad43ede)
- Medium 1: an id that names both a staff and a person record is compared as both; the staff hit no longer skips the person comparison. Test added first.
- Medium 2: `FlagAdmin.approve` records each same-person question the store asks and refuses (FLG-012, reason `not_asked`) unless the store asked about the very proposal it returned and every answer was exactly False. Tests: a store that never asks, one that ignores a True answer, one that asks about another proposal, one that asks twice and keeps the False.
- Low 3: the channel-match residual is named in the `same_human_as_any` docstring (matches ADR-0085). Low 6: the Decisions line on Q-482 is corrected. Low 7: `_staff` calls `require_human`; a service-kind staff token that claims MFA is refused (FLG-010); docstring updated.
- Not fixed here: Low 4 (channel normalisation, `identity/models.py`, not in this diff; PLT-048 channel-write row), Low 5 (host passes canonical ids; README follow-up), Low 8 (durable queue must check and append in one transaction).
- Control-plane tests: 1001 passed.
