# Session log: dsc-024-review-lows

Date: 2026-12-16
Author: eldon
Tool and model: claude-code, Claude Opus 5.5 (advisor Opus; security review by a Sonnet subagent)
Plan IDs: DSC-024

## Summary
Fixed two of the three open Lows from the 0.2.0 security review of PR #739 (head 739ab1a9) with tests written first; the third needs a founder decision and is recorded in ADR-0123.

## Files touched
- connectors/messaging/messaging_connector/__init__.py: `first_receipt_for(tenant, message_id)` looks up the source message in the revoke's own tenant only (Low a).
- connectors/messaging/messaging_connector/consent.py: `stop_time` passes the revoke's tenant; new `_lift_refusal`: a keyword opt-in lifts a contact STOP only when sent after the compare time of every contact STOP on its key since the contact's last grant, each capped at its `revokedAt` plus the 300 s skew (Low c, stricter than rule 18, no contract change). A Sonnet security review of bc81692d found that the first version checked only the standing revoke (an earlier STOP arriving last hid a later one); fixed with `test_v020_review_lc_an_earlier_stop_arriving_last_does_not_hide_a_later_one`. The advisor then found that an undated STOP whose source message was purged would make `stop_time` raise and refuse every later opt-in; an undated STOP is now bounded by its `revokedAt` (test `..._an_undated_stop_whose_transcript_was_purged_never_locks_the_contact_out`).
- connectors/messaging/tests/test_msg_refusals.py: `test_v020_review_la_*` and four `test_v020_review_lc_*` tests; each fails on 739ab1a9 and when its guard is removed.
- connectors/messaging/tests/test_msg_rules.py: the rule 37 test calls the tenant-keyed lookup.
- docs/decisions/ADR-0123 (Proposed): Consequences list which Lows are fixed and which is left.

## Decisions
- Needed from Eldon: what counts as an impossible but well-formed provider time (Low b). A far-past time on a STOP makes it stale against a later grant, as rule 16 intends for a real old replay; telling a provider's wrong time from a replay needs a new contract rule and possibly a new `providerTimeRejected` value, plus contract tests outside this task's paths.
- Needed from Eldon (optional): whether to refuse every keyword opt-in within 300 s of a STOP, which would close the cross-provider clock residual of Low c.

## Tokens or cost
Unknown.

## Next step
Partner review of the new head (docs/decisions/ is shared), Eldon's line-by-line naming the new head, and Eldon's answer on Low b (DSC-024).

## Addendum: wording fix after 5c221568
Claude Sonnet 5.5. Text only (PR #739 delta 4, item 23): "missing or malformed" now reads "missing, malformed or implausible" in the schema `providerSentAt` description, the `consent.py` rule 30 comment and `_lift_refusal` docstring, the `test_messaging_rules.py` docstring, `contracts/README.md`, `connector-messaging.md` and the ADR-0123 title (Proposed, not on main) with its index row. Low b is built as ADR-0123 decision 6 (5c221568). Next: partner review of the new head (DSC-024).
