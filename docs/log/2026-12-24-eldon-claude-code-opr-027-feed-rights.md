# Session log: opr-027-feed-rights

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-027

## Summary
The second part of ADR-0097 item 8, stacked on the branch `opr-027-feed-switch-on`: who sees what in the live feed now follows the tenant's real roles and rights, and the feed's limits can be measured with one command. The route stays off.

## Files touched
- services/operate/agui/rights.py: new; the map from screen to role, the resolver and the authorizer, from the generated Tool API definitions and a record reader.
- services/operate/agui/updates.py: `surface_roles` is asked per tenant and once per poll, under the time limit; without a callable the route answers 404. 16 shared threads instead of 8.
- services/operate/agui/ports.py: `IdentityAdapter` read a role's `id`, which the identity service does not have, so real roles never matched. It reads `name` and refuses a role without one. The chat stream uses the same adapter.
- services/operate/agui/notifications.py, outbox.py: a notification carries the Blueprint entity of its record for the authorizer; it is never sent.
- services/operate/tests/agui/: new test_updates_rights.py (real generator, real identity service), updates_load.py (the measurement) and test_updates_load.py; two older tests use the map as a function.
- docs/decisions/ADR-0097 (Proposed): items 3, 8 and 9, new item 10.

## Decisions
- Rights come from the `<entity>.get` definition of the applied revision, the source the chat's tools and the search use, so the feed cannot show more than they do. No role list of its own.
- The record is read again for every item and frame. Price: about three identity checks, three definition look-ups and three record reads per item and stream. The measurement shows what that costs.

## Checks
- The suites ran on GitHub (PR #1013). First run: the tests with the real identity service gave its two sign-in realms the same audience, which it refuses; the fixture was wrong and is corrected.
- Load measurement, on a busy laptop, 30 streams, 5 ms per outside call. First run, with 8 shared threads: one of five cells failed. While one tenant's identity service hung, the other tenants waited 4.30 s (95 of 100 events; the limit is 4 s). Its ten streams held every shared thread. With 16 threads all five cells pass; the same figure is 2.30 s. The limit was not changed.
- Each of 17 guards of this part, the thread count and the sum of the time limits taken out once: every one turns a test red.

## After the first push
- The question what the audit log keeps of the repeated identity checks is answered from Eldon's side on Eldon's general word; the partner's yes is pending (ADR-0097 item 11, with the exact words). Built here: a stream counts the checks that say yes again and records one number per person, screen and minute; openings and refusals stay single records.
- services/control-plane/identity/service.py, audit.py: `verify_customer_token(repeated=...)` and `record_repeated`. services/operate/agui/ports.py, updates.py, streaming.py: the count, and a stream that is left writes its last number off the event loop. Tests: test_updates_checks.py and two in the identity suite.

## After the first review (Claude Sonnet 5.6)
- High, merge with #1004: the stand-in claims in the tests carry `kind` now. #1004's own test hands the adapter the role as a bare string, which the identity service never does; whichever of the two PRs merges second changes that one line (see the PR text).
- Medium, removals: a deleted record gave no item, so a removal never reached a screen. The record reader now has to know the last owner and places of a deleted record; exactly those who could see it get the removal, without the name. Texts without a name read as a sentence, also for people from whom the name is hidden.
- Medium, what is left: the plan row OPR-027 carries the full list and what is built; ADR-0097 item 8 points to it.
- Low, ports.py: the comment no longer names a check that does not exist yet.
- The role taken away during any of the four reads of a record is a test with the real identity service.
- main came in through the first branch.
- Checked locally: the agui tests (401 passed) and the identity tests (731 passed); each of the 15 new guards taken out once. 14 turned a test red. For one (an identity adapter that can record a number but cannot ask again) the test did not notice that the stream had ended at once; the test now demands a stream that ran.
- Merged tree with #1004 at 26a063835, tried locally: the agui tests pass; test_gateway_caller.py fails in the one named test and passes with the one line changed.
- Load measurement again, because calls.py changed: all five cells pass, 95 of 100 events within 2.21 to 2.93 s, longest silence 4.0 s.

## Tokens or cost
Unknown.

## Next step
The two real sources (applied definitions, record reader), the producers of the events, the alert hooks and the gateway's cookie session. The pull request lists them.
