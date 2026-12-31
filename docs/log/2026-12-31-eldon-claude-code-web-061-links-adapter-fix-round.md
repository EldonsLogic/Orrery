# Session log: web-061-links-adapter-fix-round

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
One fix round on #1204 after its first read by another model, with what the reads of #1205 and #1202 left for the store. Nothing is live, and `0001_public_links.sql` is as it is in #1202.

## Files touched
- `services/gateway/public_links/`: `adapter.py`, `store.py`, `ports.py`, and the migrations 0002 and 0003, changed in place: they are not on main and no database has run them.
- `services/gateway/tests/test_web_061_*`: a test for each point below, red before the change.
- `docs/decisions/ADR-0190`: still Proposed. Points 3, 8, 9 and 10, the alerts, and the two removals.

## Decisions
- **Late answer for another company:** whom the answer is for is looked at before the time. It raises its alert, late or not.
- **Links that cannot be ours:** a number that was never issued raises its alert whatever else is wrong with the link, and so does a link of another kind. The alert on a ref that was never made came over from #1205. The visitor gets the same answer as before.
- **A checkout whose first answer was lost:** the payments service may now answer `ended`, once it is certain that no money can come in on the checkout of a key. Only then does the invoice get a new key early. Whether `ended` is true cannot be checked from here, and no payments service exists yet. So the safe side is chosen: after an error the key stays, nothing new is opened, and at the second failure an alert goes to a person.
- **Removed contacts and companies:** the removal leaves a mark of each link, two hashes and a day. An old click gets the same answer and a log line, and no alert. The reason against it is in the ADR: if that person comes back as a new contact, the old link does not stop the new mail.
- **From the partner's read of #1202 (review 6567815830):** who acted is held to the shape of an id (A); the public side can write the words of its own operations only (B); the removal of a company takes the visits to its shop addresses and the request ids with it (C). They are here because the head of #1202 stays as it was read.

## Checked
- On throwaway PostgreSQL 17.12 servers on the Mac: 73 tests of the public links pass (34 store, 24 adapter on PostgreSQL, 15 adapter alone). 23 rules broken one at a time in scratch copies: each turned a test red, and the unbroken copy passed.
- The three migrations, both removals and the take-out ran as an owner without superuser rights.
- The other 1,276 gateway tests: 3 errors, the known spool tests of the Mac.
- Own security read of the diff: rights and search path of the new functions, what the public login learns, what a mark holds, the order of locks, alerts when the store is down. Nothing open.

## Tokens or cost
Unknown.

## Next step
WEB-061: join this head into #1205 and finish its round, then a re-read of both by another model and the partner's Tier 3 review.
