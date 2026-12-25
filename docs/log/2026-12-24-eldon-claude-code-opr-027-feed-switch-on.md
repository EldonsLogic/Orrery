# Session log: opr-027-feed-switch-on

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-027

## Summary
Three of the gaps ADR-0097 item 8 lists before the live feed may be switched on are closed: a bounded retry of items nobody could decide, alert hooks that cannot hold the feed, and a time limit on every outside call. The route stays off.

## Files touched
- services/operate/agui/calls.py: new; runs an outside call on a thread of its own with a time limit, four places per tenant and kind of call, limits on stuck calls in the process.
- services/operate/agui/alerts.py: new; hands alerts to the hook on one thread of its own, limited per name and tenant and in all.
- services/operate/agui/updates.py: every call to the verifier, feed, authorizer, audit store and tenant lookup goes through the time limit; an undecided item holds the position and is asked about again, up to `undecided_tries` polls; a page that takes long is continued on the next poll.
- services/operate/agui/outbox.py: a resolver that fails or does not answer gives an `Unresolved` in the event's place; a first backlog is looked up newest first and only as far as it is shown.
- services/operate/agui/notifications.py: `Unresolved`. core.py: no answer from the identity service is a fault, not a sign-out. app.py: the updates request is answered off the event loop.
- docs/decisions/ADR-0097 (Proposed): items 3, 4, 8 and new item 9. contracts/updates-stream.md: one sentence on `live.ping`.
- services/operate/tests/agui/: new test_updates_retry.py and test_updates_calls.py; alert limits in test_updates_alerts.py; four older tests follow the new behaviour of an error (undecided, not denied).

## Decisions
- An undecided item holds everything behind it instead of being overtaken: order and one-position cursors stay, nothing is sent twice, and a service that is down gets one question per poll, not one per item. Price: an event that can never be decided delays its tenant's streams by one round of tries (about 30 s). In ADR-0097 item 4.
- The advisor and sub-agents were not used (the brief for this work excludes both).

## Checks
- The suites ran on GitHub (PR #1003). First run: one older test of this feed failed, because it expected an error of the authorizer to count as a refusal; it follows the new rule now. The step for CMP-046 is red on main too, until #995 is merged.
- Run locally: each of 16 guards of this part taken out once. 15 turned a test red. The one that did not (the place the feed has scanned to must not pass over an undecided item) got its test.

## After the first review (Claude Sonnet 5.6)
- High, calls.py: the limit on calls that never return missed calls still running, and at 32 every tenant was refused. Now each tenant and kind of call has four places for running and stuck calls together, further calls wait for a place inside their own time limit, and at the limit of the process only keys with a stuck call are refused. A question that was not put because of others is not a try, so no item of a healthy tenant is given up (updates.py, outbox.py, notifications.py).
- Low, updates.py: roles taken away while the record is read stopped the next frame only. The identity is now the last question before a frame leaves. This needs no further call.
- Added beyond the finding: a ceiling of 256 stuck calls. The tenant lookup is keyed by host name, so without a ceiling nothing would limit the threads while that lookup hangs.
- main merged.
- Checked locally: the agui tests (323 passed), and each of the 10 new guards taken out once: every one turns a test red.

## After the re-check (Claude Sonnet 5.6)
- Medium, calls.py: with four places for ten streams, an identity service that needed 0.7 s made 4 of 10 streams fail. Each tenant and kind now has a place for every step thread, and the limits are on stuck calls only: 4 per tenant and kind, 16 per tenant, 32 and 256 in the process. One tenant can hold at most 31 stuck calls (24 before); with 16 places and no limit per tenant it would be 96.
- Medium, updates.py: every spelling of a host was a key of its own. Only `<company>.<product_domain>` is looked up, in one spelling; another host is refused without a lookup; lookups have their own limits. `product_domain` is a new required setting; without it the route is off. A refused lookup is logged and alerted.
- Not taken: waiting longer for one of four places. It keeps 24, but a waiting stream holds a step thread the whole time, up to several seconds per call, which slows the other tenants.
- main merged.
- Checked locally: the agui tests (366 passed), and each of the 17 guards of these fixes taken out once: every one turns a test red. The measurement of a slow identity service stands in the log of #1013: with four places 4 of 10 streams failed at 0.7 s, now none.

## A red check at 015970a58
- `python-tests` failed in `test_a_company_whose_services_all_hang_stays_below_the_limit_of_the_process`, new in that push: it expected exactly 31 stuck calls, which needs 16 threads to start within 50 ms. On GitHub it was 29. The limit held, the test was wrong. It now asserts the limit, which holds at any speed. The other new tests that leaned on a short time (threads at one moment, a healthy call with a limit of 50 ms) are changed in the same way. No product code changed.

## After the second re-check (Claude Sonnet 5.6, 2026-12-25)
- Medium, app.py: connects ran on the step threads of the open streams. New connects.py: threads of their own, 10 places per company, 40 in total. Past either a connect is refused at once with 429; a place comes back when the work has ended, also after an error, a time limit or a client that went away.
- Added beyond the finding: what a connect asks (lookup, sign-in check, audit) is counted apart from what open streams ask. Before, four connects with a made-up token on a hanging identity service were enough to get the checks of that company's open streams refused.
- The probe of the reviewer again (192 connects, call limit 0.5 s, poll 0.25 s), longest silence of another company's open stream: invented names while the lookup hangs 12.42 s before, 0.25 s now; one company with an identity service that needs 0.4 s 10.02 s before, 0.26 s now.
- Left, in ADR-0097 item 9: a stranger can still use up the places for connects while a lookup or identity service hangs or is slow. New screens then get 429 until places come free. That needs the gateway's limit per sender.
- main merged, no conflict.
- Checked locally: the agui tests (376 passed, 1 skipped), and each of 14 guards taken out once: every one turns a test red.

## Tokens or cost
Unknown.

## Next step
Second PR, stacked on this one (OPR-027): the real map from screen to role, resolver and authorizer, then the load measurement.
