# Session log: sec-026-round-4-1229

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
One round on PR #1020: main joined at `b7a53a29d`, the tests of the phone link (OPR-015, #1016) moved to the checked calls, and the small Lows of the two reads of `eba7d9617` closed.

## Files touched
- services/operate/tests/channels/test_channels_phone.py: the tests with the real identity service end a membership as the product does now: the owner with a ticket, two staff admins for a suspension, the person for their own sessions. More than before: an owner who signs the person out, a suspension that was lifted again, and a removal that identity refuses and that leaves the link.
- services/control-plane/identity/support.py: our staff who try to end a visit read IDN-006 whether the visit exists or not. Before, an unknown id read IDN-042.
- services/control-plane/tests/identity: test_sec026_log_place.py (that answer), test_sec026_tenant_suspension.py (the store applies no request from before another suspension and lift; the time of a visit starts after the ticket).
- docs/decisions/ADR-0118 (stays Proposed), "As built": who can end a visit, how long the gap of a role taken away is, what a log that fails after the write leaves behind, open invites after a lift, an admin who removes themselves.

## Other callers on main
Searched all Python files for the removed or changed calls of identity and its store: only the six places in test_channels_phone.py. The product code of the phone link calls none of them. It asks identity at every message for the membership of now and its version, so a link ends without a call from whoever ends the membership.

## Decisions
- A record that fails after the write is described and not changed: an intent record or one transaction is a choice for all acts that write first, and it belongs before a route.

## Tests
- Red before: 9 tests of test_channels_phone.py on the joined tree, and the new test on the answer to our staff. The two other new identity tests pin what was right already: each turns red when its guard is taken out on a copy (the comparison of `suspension_seq` in the write; the clock read after the ticket).
- On a copy, the version check of a phone link taken out: 4 tests red. The question whether a person has left taken out: 3 red.
- The counts of the full suites are in the PR text.

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision and their answers to the questions in the PR text.
