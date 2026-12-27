# Session log: dsc-026-sender-domain

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: DSC-026

## Summary
A company can name its own sender domain. A pinned public suffix list says which domain is the registered one, a code of the company at that domain proves it, and one company has each name (`EML-019`). Draft PR #1070, Tier 3, stacked on #1051.

## Files touched
- `connectors/email/email_connector/suffix_list/`: the public suffix list, unchanged, with its MPL-2.0 text and `PROVENANCE.md`; rows in `docs/legal/licence-register.md` and `NOTICE.md`; `.pre-commit-config.yaml` leaves the folder byte for byte, as it does for the look-alike list.
- `connectors/email/email_connector/registered_domain.py`, `sender_domain.py`, `sender_domain_labels.json` (English and Arabic), `memory_store.py` (`settle_domain`, `domain_codes`), two test files, `README.md`.
- `contracts/connector-email.md` and `.schema.json` 0.3.0, `contracts/README.md`, one contract test.
- `docs/decisions/ADR-0163-sender-domain-proved-at-the-registered-domain.md` (Proposed), the index, `docs/open-questions.md` (Q-976), `docs/PLAN.md`.

## Decisions
- ADR-0163, Proposed, pending on both sides. Q-976 has three points for the founders; the code does the stricter thing until they are answered.
- The list is a pinned file, not a package: no new dependency, and a renewal is a reviewed change.
- No DNS is read in this slice. The row asks for the DNS checks, so they stand behind a port with a fake.

## Test runs
- 1,613 connector tests and 1,377 contract tests passed on this machine, each with only the packages that its GitHub step installs.
- At `7c4dfcaf6` the connector step on GitHub was red: the new test file imported `jsonschema`, which that step does not install and this machine had. The connector tests now check the fields without it, and a contract test holds the records the connector writes to the whole schema.
- 67 guards were taken out of a copy one at a time, from a green start; each turned a test red. A first run showed four that did not: two got a test case, one a test, and one branch was not needed and is gone.
- The expected results for the list are the public tests of its authors at the pinned commit, plus the endings of our four countries.
- `check_contracts.py`, `check_docs.py`, repo hygiene, secret scan, plan independence and licences: OK.

## Review round 1 (claude-sonnet-5-6 at `c6842dbe5`, changes needed)
Every point was reproduced first (65 red tests) and none was refused. All in this PR:
- **H1, an old answer gives a sold domain back.** `settle_domain` writes only if the record and the code are still those the check started from, and a company that loses a domain gets a new code. One more case came up: a company that was never verified but whose code stood in the old zone. A code from before the holder's proof now takes nothing and is replaced. A test runs two real threads.
- **M1, one answer stops invoices.** An open answer changes nothing for a verified domain; a failure warns and stops it only when a check 24 hours later still sees it (`FAIL_AFTER`, Q-976 point 4, open). Only a company new at the registered domain moves a domain. `repeat_check` is for the later job and takes verified domains only. New optional contract field `failingSince`.
- **M2, a renewed list.** A stored name that the list no longer takes fails at its next check, with an alert. A code at the old registered domain counts until the new one is there.
- **L1 to L5.** The code is made before the name is kept; Latin pieces in Arabic texts are isolated; hidden characters and other scripts have their own words; "sending has stopped" and "will stop" have their own words; audit rows have user and time, and naming writes one.
- Corrected sentences in ADR-0163, `PROVENANCE.md` and `README.md`; the CNAME question stands under "Not yet built".
- 1,660 connector tests and 1,377 contract tests passed. 109 guards were cut out of a copy one at a time, from a green start: 108 turned a test red; the last (skipping the comment lines of the list) changes no result.
- Not checked: real DNS, the Arabic texts in a browser and by a native reader.

## Review round 2 (claude-sonnet-5-6 at `83e3e5175`, RULES 42 PASS, one Medium and two Lows)
All reproduced first (11 red tests), none refused:
- **Medium, a company that has a name there could never take the former owner's name.** Its first proof without the holder's code in the answer now warns the holder; a check 24 hours later that still misses the code moves the name. The wait has its own start (`missedSince`, beside the holder's code), so an older failure of another kind does not shorten it, and any answer that has the code ends it.
- **Low 1.** The same step covers the code at the old place after a renewal of the list.
- **Low 2.** Sentences in ADR-0163, Q-976 and the PR; the name server that never agrees stands under "Not yet built".
- Found while building: a company whose name had failed by its own checks could take it back with an old zone, if the next holder already had another name there. Every new proof of a name now makes the older codes of others old.
- 1,673 connector tests and 1,377 contract tests passed. 145 guards cut one at a time, 144 red; the last (comment lines of the list) changes no result.

## Brought up to #1051 at `3bf558dd4`, with #1007 at `b3453d892` (2026-12-26, claude-opus-5-6)
- Five text clashes, joined by hand: `connectors/email/README.md`, `contracts/connector-email.md`, `docs/PLAN.md`, `docs/decisions/INDEX.md`, `docs/open-questions.md`. The questions keep the state of #1051: Q-973, the 20 percent of Q-942 and the rest of Q-944 are open. The tests that add a key version came with the base; none of this branch needed a change.
- Where the parts meet, new tests showed two faults, both fixed here. A campaign went on from a domain that was lost while it ran: the gate reads the domain before each mail now. When a newer list moved the registered domain of a name, its campaign count began at zero: `settle_domain` carries it.
- No fault found: a waiting event, the operator's stop without a key and the opt-out list hold when a domain is proved, sold or fails, and the new owner of a domain is not stopped by the old one's events.
- Records: ADR-0163 said that Q-944 allows two companies under one registered domain. The [log of the answers](2026-12-24-eldon-claude-code-answers-on-general-word.md) names Q-944, and #1051 counts only "one tenant for each sender domain" as answered, so this part is open and the ADR says so. Q-1004 says what is built of it.
- 1,934 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1. 12 one-line breakages, one at a time in a copy, from a green start: all turn a test red; four did not at first and got a test, and one more showed a condition that was not needed.
- Not checked: real DNS, a durable store, the Arabic texts by a native reader.

## Review round 3 (claude-sonnet-5-6 at `6d01a759c`: 1 Medium, 1 Low, one guard; closed by claude-opus-5-6, 2026-12-26)
All reproduced first (12 red tests).
- **Medium, one failure stopped a company after another company's check had warned it.** The warning of such a check is about the code only. It is over when an answer has the code; another failure in that answer warns, and starts its own 24 hours.
- Found beside it: an answer with the code whose mail checks were still open left that warning standing. It ends it now.
- A company that checks again and again gains nothing by it: every check that finds the holder's code ends the wait. Two gaps at least 24 hours apart, with no check in between, still move the name; the repeating job, not built, closes that.
- **Low, a move of the registered domain gave a second allowance** to a name that joined afterwards, and to two names of which one was checked again. The counts are no longer carried over. Campaigns from all names of the company at the old and the new place wait 24 hours after a move (`warmup_moves`), invoices go on.
- The second check of the company in `_own` is taken out: the store's key names the company already.
- #1051 is taken in at `195988e8a`, with #1007 at `4c05dd80c`. Two text clashes, in the README and the question rows, joined by hand.
- 1,850 connector tests and 1,377 contract tests passed on this machine, with `cryptography` 51.0.1. 20 one-line breakages of this round and the 13 of #1007, one at a time in a copy, from a green start: all turn a test red; two did not at first and got a test.
- Not checked: real DNS, a durable store, the Arabic texts by a native reader.

## First read on GitHub at `c0e79b04d` (claude-sonnet-5-6: RULES 42 PASS, 3 Lows; closed by claude-opus-5-6, 2026-12-26)
- **Low 1, a name that joined before the old one was checked again had an allowance of its own.** Two tests showed it first, for a list that adds an ending and one that drops one. While one registered domain of a company lies under another, a campaign mail counts for both, under the lowest number of both (`limits._domain_warmup`). This holds as long as the old name is not checked again; the 24 hours after that check stay as they are.
- **Low 2.** The wait of 24 hours is point 5 of Q-976 and an open point of ADR-0163; README and contract section 10 call it proposed.
- **Low 3.** README, ADR-0163 decision 6 and Q-976 say that two short mistakes 90 days apart, with no check between them, stop a domain or give its name to another company until the repeating job is built.
- #1051 is taken in at `be463d451`, with #1007 at `68e72f459`. Two text clashes, in the README and the question rows, joined by hand.
- 2,349 connector tests and 1,377 contract tests passed on this machine, with `cryptography` 51.0.1. 7 one-line breakages of this round and the 25 of #1007, one at a time in a copy, from a green start: all turn a test red; one did not at first and got a test.
- Not checked: real DNS, a durable store, the Arabic texts by a native reader.

## The founders' answers (2026-12-27, Claude Opus 5.6; words only, no code changed)
- Eldon answered Q-976 points 1 to 5 as recommended: "Yes to all 10", [rows 3, 4 and 5](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649). There is no answer of the partner on this PR, so Q-976 is open for the partner. Q-944 and Q-1004 are answered by both. ADR-0163 stays Proposed.
- L1 of the partner side's read is right: "an old answer moves nothing" was not true while a check is under way. ADR-0163 decision 5 says now what the check protects and which holder it stops all the same. The code is for the next slice, with L2, L3, L5, L6, L7 and L9.
- #1051 is taken in at `e5409e92c`, with #1007 at `0e4e64233`. Clashes solved by hand, words only: the connector's README, contract sections 4 and 10, the plan row, the ADR index and the question rows. Every row kept, no number twice.
- Open for both: the acknowledgement of MPL-2.0 for the suffix list, and the 90-day limit in Q-729.

## Tokens or cost
Unknown.

## Next step
DSC-026: the real DNS reader of a sender domain and the job that repeats its check, or connect staging (`EML-011`, `EML-015`). The full list is "Not yet built" in `connectors/email/README.md`.
