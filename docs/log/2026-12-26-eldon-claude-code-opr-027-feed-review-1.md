# Session log: opr-027-feed-review-1

Date: 2026-12-26
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-027

## Summary
The partner's review of PR #1003 at `dc1525d8` (three Mediums, six Lows, by Claude Sonnet 5.5) is worked in. All nine points were right. The route stays off.

## Files touched
- services/operate/agui/steps.py: new; the threads for the steps of the open streams, with a share for each company and a line of its own for what is above it.
- services/operate/agui/tries.py: new; how often a company asked about an undecided item, over all its connections, bounded.
- services/operate/agui/updates.py: uses both; a position from the first read on; a given-up item ends the poll; every one is audited, at most 20 per stream.
- services/operate/agui/outbox.py: a first backlog that meets a fault or a slow look-up goes on from its oldest event.
- services/operate/agui/alerts.py, calls.py, streaming.py: a kept part of the alerts; at most 16 idle threads per set; wording.
- docs/decisions/ADR-0097 (still Proposed): items 2, 4, 8, 9 and two rejected alternatives.
- services/operate/tests/agui/: new test_updates_steps.py; more in the tests for retry, alerts, calls, updates and the outbox feed.

## The points
Each Medium was first shown by a test on the old code.
- M1. Eight of ten streams of one company waited for its slow feed and took all eight threads; another company got no frame. Now a company runs at most 4 steps at the same moment and never all. Left, and in item 9: two or more slow companies at the same moment can still take every thread.
- M2. A client whose connections break after two polls asked 40 times about one item and never got past it. Now the count goes on over connections, and in a run of undecided items the first takes the full round and each further one a poll. The price is in item 4: in an outage longer than a round, an open stream passes over one item per poll, where it was one per round before.
- M3. Of 20 items in a first backlog 17 were never asked about after an outage, and 7 of 10 with a slow look-up. Now every item is looked up, or given up with a count and an alert. Found on the way: an item that waited at the very start was pushed out by newer ones without a trace. The stream now keeps its first position, also when that is 0.
- L1 to L6 as the review says. L5: the new test is red without the identity read before each item.

## Decisions
- A given-up item ends the poll, so a service that is down gets one question per poll, not one for each item that waits. What comes behind a single bad item is shown one poll (2 s) later than before.
- A first read that fails asks about an event twice at most: once from the newest side, once from the oldest.
- The advisor and sub-agents were not used (the brief for this work excludes both).

## Checks
- The agui tests: 411 passed, 1 skipped (before: 376 passed, 1 skipped). The complete services/operate suite with the memory tests: 5180 passed, 1 skipped.
- Each of 29 guards of this part taken out once: every one turns a test red. One did not at first (a step whose client is gone must not run); its test looked at the wrong thing and is corrected.
- Found in the own re-read and fixed, with its test: when others had used up the tries, an item was given up although this stream's question was never put.

## After the second read (Claude Sonnet 5.6, of `dc1525d8..75dfc6ee`)
M1 to M3 and L1 to L6 closed; one new Medium and two Lows, all right, each shown by a red test first.
- Medium, tries.py: the count of the company stayed after the item was decided, so one short fault later cost a person the item. Now it ends with an answer about the item (yes or no), also when a stream that waited passes the item for another reason, and by itself after 120 s without a new try (the web client connects again after 60 s at most).
- A colleague whose question still fails after somebody else's was answered goes on with the count of the own connection, so the wait stays one round; for the company the count starts again. In ADR-0097 item 4, with tests.
- Low, tries.py: a question that was never put stored a count for the company. Now only questions that were put count there.
- Low, ADR-0097 item 4 (c) and (d): the screen is told nothing about a given-up item.
- Found on the way, same kind: when the resolver was down, screens the item is not for counted too, and their count stayed when it was back. Fixed with its test.
- Checked: the agui tests 425 passed, 1 skipped; the complete services/operate suite with the memory tests 5194 passed, 1 skipped; each of 16 guards of the count taken out once, every one turns a test red (one did not at first and got its test: a colleague the item is not for must not end the count).

## Tokens or cost
Unknown.

## Next step
PR #1013 (OPR-027) is stacked on this one and takes it over: conflicts in ADR-0097, updates.py and outbox.py, and its load measurement has to run again with the share of a company.
