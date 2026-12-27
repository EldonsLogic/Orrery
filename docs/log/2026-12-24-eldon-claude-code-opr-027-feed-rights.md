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

## After the re-check (Claude Sonnet 5.6)
- The two Mediums (places for calls, spellings of a host) are fixed on #1003 and came in through it.
- Low, audit numbers: one check covers every screen of its stream, so the numbers are added up for one screen and never across screens; the code, identity/service.py and ADR-0097 item 11 say so. A lost number stands in the log line with person, screens, minute and number. A yes after which the roles cannot be read is counted (`RolesUnread`); a yes after the time limit is in no number, and item 11 says that.
- updates_load.py: `--identity-seconds` measures a slow identity service of one tenant; a column for stuck calls. The plan row names `product_domain`.
- Checked locally: the agui tests (447 passed) and the identity tests (731 passed); each of the 4 new guards taken out once turns a test red. Merged tree with #1004 at 481013655: test_gateway_caller.py fails in its three cases of one test and passes with the one line changed; of the agui tests one failed there and here, a wrong minute in a new test, corrected since.
- Identity service of one tenant, ten streams, limit 2 s. Failed streams of the ten with four places: 0 at 0.1 s, 4 at 0.7 s, 10 at 2 s. With a place for every step thread: 0, 0 and 10. At most 10 calls were stuck. The other tenants: 95 of 100 events within 2.43 s.
- Load measurement again: all five cells pass, 95 of 100 events within 2.20 to 3.04 s, longest silence 4.1 s.

## A red check on #1003
- The test came in from #1003 and is fixed there (its log says how). Here the load test no longer looks for a stuck call in a window of 0.1 s; the cells whose service never answers check that column instead. No product code changed.

## After the second re-check (Claude Sonnet 5.6, 2026-12-25)
- The Medium (connects shared the step threads of the open streams) is fixed on #1003 and came in through it. Here a connect also asks for the map from screen to role; that call counts with the connects too, with a test that was red before.
- New test_updates_places.py: asks the feed and the check of the tool calls (#1011) the same question for each kind of scope and every pair of places. It is skipped while `toolapi/authorize.py` is not on the tree. On a merged tree with #1011 at e92ed861b it is red for the four scopes with places: a transfer between two warehouses showed in the feed to somebody whose tool call is refused, and a record in a warehouse did not show to the lead of its branch.
- The change that makes it one rule is written out in the text of PR #1013. Tried on that merged tree: the agui tests (464 passed) and three of the four test_authorize files (111 passed; test_authorize_table.py not run).
- updates_load.py opens its streams through the connect pool, as the route does, and counts stuck calls of connects too.
- Checked locally: the agui tests (458 passed, 2 skipped).
- The probe of the reviewer on this branch (192 connects, call limit 0.5 s, poll 0.25 s): the other company's open stream is silent for 0.25 s at most, in both cases (6.0 s and 5.4 s before, by the reviewer's count).
- Load measurement again: all five cells pass, 95 of 100 events within 2.17 to 2.97 s, longest silence 4.1 s. Identity service at 0.7 s and 2 s: 0 and 10 failed streams of ten, the others within 2.39 s. Price of the fix: up to 111 threads in the process when 30 screens open at the same moment, where the reviewer counted 58 to 60 before. Idle threads stay.

## #1003 after its reviews of 2026-12-26 (Claude Opus 5.6, 2026-12-26)
- Merged the head 5614ab1d of #1003. By hand: `outbox.py` (`entity` goes into the dict of `_shape`), `updates.py` (the import, the thread settings, the state of a stream), ADR-0097 items 2 to 11. One test of this branch and one of #1003 changed with it: the executor takes the company, and the screen map is a function. #1003's other tests came in as they are.
- 16 shared threads stay, now with a share of 4 for a company. So it takes four companies with slow services at the same moment to hold every thread; with #1003's 8 threads it takes two.
- The Low of #1003's second read is closed here. A person whose own question always fails, with connections shorter than a round, waited without an end when colleagues were answered in between. Now the tries of each person are counted over the own connections too, and end with the item (`UpdatesConfig._own_tries`, ADR item 4). Red before.
- Correction: this log and ADR-0097 item 11 said that the question about the audit log is answered from Eldon's side on Eldon's general word. [The log of that day](2026-12-24-eldon-claude-code-answers-on-general-word.md) names neither ADR-0097 nor this question. It is open on both sides; ADR-0097 item 11 and the plan row say so now.

### The open points of #1003, from the partner side's check of 5614ab1d (Claude Sonnet 5.5, 2026-12-26T18:11Z)
#1003 stays at 5614ab1d; they are closed here.
- Medium: whether the screen is told when a stream gives an item up is Q-991 now, open on both sides, and stands on the list of ADR-0097 item 8 and on the plan row. Nothing of it is built.
- N1, `steps.py`: when no thread could be started for a step that the pool had queued already, the place was given back twice, and the step ran later although its caller had been told that it failed. A step is taken once now, by the thread that runs it or by whoever found that none will. Red before.
- N2, `updates.py`: a first answer about an item ended the count although the question just before the frame found none. The count of the company ends when the item is decided, and so does the person's own. Red before. ADR item 4 says it, and price (a) is worded to be true.
- N3, `outbox.py`: after a fault or a slow look-up the first backlog can hold fewer items than a healthy one, and what lies further back is neither looked up nor counted. The three texts and ADR item 4 say so now. The code stays: to know how far back a healthy backlog would reach, every event in between would have to be looked up, and that is what failed.

### One rule for places: what the pull request that merges second has to do (#1011 or this one)
#1011 (at 7fe87ea6) is not on main and nothing of it is imported here. Prepared here: `FeedRights` takes the applied plan (`tenant_id`, `tools`, `locations`) in place of the tools alone, and `Record.places` is a tuple of the plan's location ids, the form `RecordFacts.places` has. Before, a record could name one place of a kind only, so the feed never saw the second warehouse of a transfer. The feed's own rule is one line now: every place of the record is one that the role names itself.

The second one does this, before it merges:
1. `services/operate/toolapi/authorize.py`: import `SimpleNamespace` from `types` and add at the end

```python
def reads(plan: AppliedPlan, facts: RecordFacts, scope: dict, user_id: str) -> bool:
    """Is this record inside this scope of this person? The rule of the tool calls, for the live feed."""
    asked = SimpleNamespace(tenant_id=plan.tenant_id, user_id=user_id)
    try:
        return bool(user_id) and _Check(asked, plan, (), None).holds(facts, facts.entity, facts.id, _scope(scope))
    except Exception:
        return False  # a place the plan does not know, as for a call
```

2. `services/operate/agui/rights.py`: `from toolapi.authorize import AppliedPlan, RecordFacts, reads`, and `_LOCATION_SCOPES` is no longer imported; `class Record(RecordFacts)` with only `title_field`, `title` and `deleted` of its own; in `authorize` keep `plan = self._plan(principal.tenant_id)` and hand it to `_inside`, which becomes

```python
def _inside(plan: AppliedPlan, scope: Scope, record: Record, person: str) -> bool:
    """The rule of the tool calls."""
    facts = RecordFacts(record.tenant_id, record.entity, record.id, owner=record.owner, places=record.places)
    return reads(plan, facts, {"type": scope.type, **({"values": list(scope.values)} if scope.values else {})}, person)
```

3. Texts: ADR-0097 item 10 (c) and the docstring of `test_updates_places.py` describe one rule, and point (7) of the plan row OPR-027 goes. No test has to change. `test_updates_places.py` (here) and `test_the_live_feed_has_no_place_rule_of_its_own` (#1011) are red until steps 1 and 2 are done.
4. When the record reader is built: owner and places come from one reader for both (`RecordReader.facts`); the feed also needs the title and the last owner and places of a deleted record.

Both rules were asked the same 276 questions on a merged tree (six scopes; no place, each of nine places and every pair). The feed shows nothing that a tool call refuses. In these cases the answers differ, and the feed is the stricter one in each:
- branch scope: a record in a warehouse, shelf or department below the person's branch, alone or together with the branch. The tool call reads it, the feed shows nothing.
- warehouse or department scope: a record that names the person's own place and the branch above it. The tool call reads it, the feed shows nothing.
- `assigned_records` (from reading the code, not among the 276): the tool calls look at the assignees; the feed shows nothing until D-3 is decided. That stays so after the change above.
Tried on a merged tree with #1011 at 7fe87ea6: with steps 1 and 2 the 276 answers are the same, and all tests of `services/operate` pass (5,309 passed, 1 skipped). Without them the four cases with places of `test_updates_places.py` and the one test of #1011 are red, as they should be.

### Load measurement again, with the share of 4
One run each on the same laptop on the same day: this code against the head before (258d2baa: 16 threads, no share). 30 streams of three companies, 5 ms per outside call. Every cell passes in both.

| Cell | Event to screen, 50 / 95 of 100 | Before | Longest silence | Before | Most stuck calls | Before |
|---|---|---|---|---|---|---|
| healthy | 0.55 / 2.30 s | 0.45 / 2.26 s | 2.3 s | 2.2 s | 0 | 0 |
| services four times slower | 2.20 / 3.23 s | 1.78 / 3.01 s | 2.9 s | 2.7 s | 0 | 0 |
| one company's record reads hang | 0.55 / 2.29 s | 0.52 / 2.37 s | 3.1 s | 3.2 s | 4 | 10 |
| one company's identity checks hang | 0.56 / 2.31 s | 0.64 / 2.49 s | 4.1 s | 4.1 s | 4 | 10 |
| one company's record reads fail for 5 s | 0.55 / 2.30 s | 0.33 / 2.18 s | 2.3 s | 2.2 s | 0 | 0 |

The identity service of one company is slow. The first number is what the other companies get; the silence is that of the slow company's own streams.

| Each answer takes | Others: 95 of 100 | Before | Longest silence | Before | Failed streams of ten | Before |
|---|---|---|---|---|---|---|
| 0.1 s | 2.29 s | 2.34 s | 3.2 s | 2.6 s | 0 | 0 |
| 0.7 s | 2.31 s | 2.33 s | 8.7 s | 4.4 s | 0 | 0 |
| 1.5 s | 2.29 s | 2.36 s | 15.9 s | 6.8 s | 0 | 0 |
| 1.9 s | 2.30 s | 2.41 s | 19.5 s | 7.8 s | 0 | 0 |
| 2 s (the time limit) | 2.30 s | 2.41 s | 8.0 s | 4.1 s | 10 | 10 |

Worse than before, and the price of the share: the streams of a company with a slow service wait for each other, so their longest silence is about twice as long. It stays under the 30 s of the web client in every cell, and would not if several services of one company were close to their limits at the same moment. Half of all events reach the screen up to 0.4 s later. Better: 4 stuck calls and not 10, and at most 86 threads in the process and not 111.

### Checks
- agui: 520 passed, 2 skipped (one is `test_updates_places.py`, which waits for #1011). `services/operate/tests` complete: 5,115 passed, 2 skipped; its memory tests: 174 passed. Contract tests: 1,362 passed. Identity tests: 731 passed.
- Red before the change: the reconnecting person (N2 and the Low), the count of the company after an answer that decided nothing, the step whose thread cannot start (N1).
- 24 guards taken out once each. 22 turned a test red at once. For two no test did (whether a screen the item is not for ends the company's count; a step from the line that a thread took before the pool raised). Both have a test now and are red.
- Docs, hygiene, contracts, plan independence, secret scan, lanes and trail: OK. The branch merges cleanly with main at e6cd9d90 and with #1011.
- The change for one rule is prepared and not made: `rights.py` does not import `toolapi.authorize`, since #1011 is not on main.

## Two reads of c176b90e (2026-12-26, Claude Sonnet 5.6 on Eldon's side, Claude Sonnet 5.5 on the partner's side), worked in by Claude Opus 5.6
Both passed, with these points to close. M1, L1 and L3 were shown first by a test or a cell that failed.
- M1, `rights.py`: a plan of another company, or without one, was used. Every right is read through `_applied` now, which refuses a plan whose `tenant_id` is not the one that was asked for. It is a fault and not a no: a screen does not open or ends as failed, and an item is undecided.
- L1, `streaming.py`: nothing was sent while a step waited or ran. With an identity service at 1.9 s and record reads at 0.9 s a stream was silent for 33.1 s, over the 30 s of the web client. Now a comment line goes out when 10 s have passed without bytes and a step still waits or runs (`alive_seconds`). The combination is a cell of the load run. ADR-0097 item 9, `contracts/updates-stream.md` and the comment in `web/app/src/updates/ssePort.ts` say what comes when, and that the wait itself is as long as before.
- L2, `updates.py`: the check that the roles are unchanged before a frame had no test. New: one of two roles is withdrawn just before the first frame. The check held; without it the test is red.
- L3, `rights.py`: after a rename the old name could go out for one poll. Closed in code: the item is undecided then, and the next poll looks it up again and sends the new name. To leave the name out instead would have dropped the item when the rename falls between the decision and the frame. Price: the alert `authorize_failed` fires for it, with `NameChanged` in the log line.
- L4: the question of ADR-0097 item 11 is Q-1006 now, open on both sides, and stands in item 8 and on the plan row.
- For the change to one rule for places (above): `plan = self._plan(principal.tenant_id)` in step 2 is `plan = self._applied(principal.tenant_id)` now. The rest is as written. It stays prepared and is not made.

Load, all cells again on this code, one run each on the same laptop. Every cell passes. "Silence" is the time without any byte, which is what the web client counts; "wait" is the time a screen waited for a frame.

| Cell | Event to screen, 95 of 100 | Longest silence | Longest wait for a frame | Failed streams of ten |
|---|---|---|---|---|
| healthy | 2.32 s | 2.3 s | 2.3 s | - |
| services four times slower | 3.22 s | 2.9 s | 2.9 s | - |
| one company's record reads hang | 2.32 s | 3.1 s | 3.1 s | 0 |
| one company's identity checks hang | 2.32 s | 4.0 s | 4.0 s | 10 |
| one company's record reads fail for 5 s | 2.29 s | 2.3 s | 2.3 s | 0 |
| one company's identity 1.9 s and record reads 0.9 s (new) | 2.32 s | 10.0 s (33.1 s before) | 33.1 s (33.1 s before) | 0 |
| one company's identity 0.7 s | 2.31 s | 8.7 s | 8.7 s | 0 |
| one company's identity 1.5 s | 2.31 s | 10.0 s | 15.9 s | 0 |
| one company's identity 1.9 s | 2.32 s | 10.0 s | 19.5 s | 0 |
| one company's identity 2 s (the time limit) | 2.31 s | 8.1 s | 8.1 s | 10 |

The first column is what the other companies get. The slow company's screens are as late as before; only their connection is no longer given up. The stand-ins leave two things out: the identity service is asked once per check where the real one is asked for the person and for the roles, and no numbers of repeated checks are written. Both look-ups of the real one share the one limit of 2 s, so a time in the table stands for the two together. The script says what is left out.

Checks:
- agui: 530 passed, 2 skipped (one is `test_updates_places.py`, which waits for #1011). `services/operate/tests` complete: 5,125 passed, 2 skipped; its memory tests: 174 passed. Contract tests: 1,362 passed. Identity tests: 731 passed. Web, `app/src/updates`: 115 passed, one of them new (a comment line keeps the stream open and is no frame).
- 14 lines of this round taken out or changed once each: 9 turned a test red at once. For four no test did: the time to a comment line is counted from the last bytes (three places in `streaming.py`), and a name that was cut to its length is still the same name. Each has a test now and is red. The last one, the empty line after the comment, makes no difference to a client.
- Merged tree with #1011 at 7fe87ea6 again: with the prepared change for one place rule all tests of `services/operate` pass (5,319 passed, 1 skipped); without it the same five are red as before.
- Docs, hygiene, contracts, plan independence, secret scan, lanes and trail: OK. Merges cleanly with main at e6cd9d90.

## The rest of N2, and an older Low (2026-12-26, read by Claude Haiku 5.5 on the partner's side at c176b90e), worked in by Claude Opus 5.6
Both were shown first by tests that failed on 74b61316.
- N2, `updates.py`: the count of the tries ended only behind the loop over the frames. When the stream ended inside it, the counts of the company and of the person stayed for up to 120 s, and one short fault in that time could cost somebody the item. Now `decided` ends them with the answer itself: before the frames for an item that is not shown, and right after the question before the first frame for one that is. Tried: the client leaves at the first or the second frame, or while the item is asked about; sending fails; the server stops; the person's role changes, the person is signed out or the identity service does not answer between the answer and the frame.
- One more case of the same kind, found on the way: an item waited because the resolver failed, and then the resolver said that it is for nobody. The feed leaves it out from then on, so no line saw it again and its count stayed. The stream ends the count now when a page goes past the item it waited at.
- An item without an answer keeps its count: while it waits, when an answer is followed by a question without one, when the stream ends before the question, and after it was given up. All four have a test.
- Low, `steps.py`: when a step from the line could not be started for another reason than a `RuntimeError`, its place was lost, and the step that had just ended never got its answer either. Every error is caught there now, as in `submit`.

Checks: agui 558 passed, 2 skipped; `services/operate/tests` complete 5,153 passed, 2 skipped; memory tests 174 passed; contract tests 1,362 passed. 18 lines of this round taken out or changed once each: 16 turned a test red at once, two have a test now and are red. The load run was not repeated: nothing about time or threads changed. Docs, hygiene, contracts, plan independence, secret scan, lanes and trail: OK.

## The reads of 160c340e (2026-12-26, Claude Sonnet 5.6 and Claude Haiku 5.5 on Eldon's side, Claude Haiku 5.5 on the partner's side), worked in by Claude Opus 5.6
Each point was shown first by a test that failed.
- Medium B, `tries.py`, `updates.py`: when colleagues had used up the tries for an item, a person got one question and then lost the item. Now a person's own questions alone decide: a full round for everybody. The count of the company is gone from the code, and with it one of the two counts; price (d) of ADR-0097 item 4 is gone too.
- What the count of the company was there for still holds. A client that reconnects does not start again (the person's count). Ten people who look at the same time are past an item nobody can decide after one round, 30 s, all at the same moment, and who comes later holds up nobody else (`test_an_item_nobody_can_decide_holds_each_screen_for_one_round_and_nobody_for_the_round_of_another`).
- The price: who comes later waits an own round, up to 30 s, for what lies behind such an item. Before it was one question, and the item was lost. Items directly behind a given-up one still get one question each, as item 4 says. Whether the screen is told is Q-991, open on both sides.
- The red `python-tests` on GitHub: the test looked too early, no place is lost. The last step of a stream closes its generator, and the stream does not wait for it; the test counted places before that step had ended. With the closing step held for 0.3 s the old test fails every time. It waits now until every thread of the pool has ended and then counts, so a place that stays counted still turns it red. A new test holds the closing steps of ten streams, in their threads and in the line, also with an error in each. Besides that, 183,010 streams that ended in every way (finished, left, cancelled, error while sending) on small pools: no place was left counted.
- Low A, `updates.py`: a rename between the two frames of an item dropped the second frame. It has no name in it and goes out now. ADR item 10 says so.
- Low C, `updates.py`: a rename raises no alert and is not counted as a failed authorizer any more (`NameChanged` stands in `notifications.py` now, since the stream has to know it). It ends a run too, so a renamed item behind a given-up one has a full round. An item that is renamed at every question is given up after a round, with the alert `item_given_up`.
- Low, `contracts/updates-stream.md`: version 0.2.0 with a changelog, and the same version in the list of `contracts/README.md`; a test compares the three.

Load, the six existing cells again, one run each on the same laptop, all pass:

| Cell | Event to screen, 95 of 100 | Longest silence | Longest wait for a frame | Failed streams of ten |
|---|---|---|---|---|
| healthy | 2.31 s | 2.2 s | 2.2 s | - |
| services four times slower | 3.23 s | 3.0 s | 3.0 s | - |
| one company's record reads hang | 2.31 s | 3.1 s | 3.1 s | 0 |
| one company's identity checks hang | 2.32 s | 4.0 s | 4.0 s | 10 |
| one company's record reads fail for 5 s | 2.31 s | 2.3 s | 2.3 s | 0 |
| one company's identity 1.9 s and record reads 0.9 s | 2.31 s | 10.0 s | 33.1 s | 0 |

Checks: agui 572 passed, 2 skipped; `services/operate/tests` complete 5,167 passed, 2 skipped; memory tests 174 passed; contract tests 1,362 passed. 21 lines taken out or changed once each: 20 turned a test red at once, one has a test now and is red. Docs, hygiene, contracts, plan independence, secret scan, lanes and trail: OK.

## Three red tests after main came in (2026-12-27, Claude Opus 5.6)
- `services/operate/tests/runtime/test_gateway_caller.py` came with #1004. Its stand-in for the identity service answered with the role as a bare string, and `IdentityAdapter` refuses a role without a name. The first review of this pull request named the line beforehand. The stand-in answers with the identity service's own `RoleInfo("sales")` now; what the test proves is the same.
- No product code changed. The real `IdentityService.caller_roles` answers with `RoleInfo` items only and refuses anything else (IDN-012), and main brought no other caller of the adapter.
- ADR-0097 item 4 (still Proposed): both founders chose (a) in Q-991; the mark on `live.ping` is still to be built.

Checks: the file 13 passed (3 of them failed before); `services/operate/tests` complete 5,971 passed, 2 skipped; identity tests 792 passed. Docs, hygiene and plan independence: OK.

## Tokens or cost
Unknown.

## Next step
The two real sources (applied definitions, record reader), the producers of the events, the alert hooks and the gateway's cookie session. The pull request lists them.
