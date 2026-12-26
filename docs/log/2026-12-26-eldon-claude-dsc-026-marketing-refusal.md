# Session log: dsc-026-marketing-refusal

Date: 2026-12-26
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: DSC-026

## Summary
The send gate now refuses marketing to a contact in Saudi Arabia or the UAE, or whose country cannot be established (the clause of the DSC-026 row, ADR-0165). A read had found this refusal missing in PR #1007.

## Files touched
- `connectors/email/email_connector/gate.py`: `MARKETING_COUNTRIES` (Egypt and Qatar) and one check in `_recipient_check`. Any other country, or none, is refused with `EML-004`, whatever consent is on record. A batch skips and counts the person.
- `connectors/email/tests/`: new tests in `test_send_gate.py`; the shared synthetic contacts moved from SA to EG, with the matching rows in the suppression-lift, unsubscribe and webhook tests.
- `connectors/email/README.md`: the rule.

## Decisions
- Code `EML-004` ("No granted email marketing consent for this contact and country", contract section 11): until LEG-011 answers, no consent on record for these countries can be relied on. The gate already uses it for a country that differs from the contact's. The contract is unchanged.
- Qatar stays allowed as before: the row names Saudi Arabia, the UAE and an unknown country only. The consent answers for Egypt and Qatar are LEG-022. `live` stays refused for every country.

## Checks
- Before the change 12 of the new test cases failed; after it the connector suite passes (1,421).
- Adding SA and AE to the list turns two tests red. Taking out the older check (send country equals contact country) turns one red.

## Findings of the partner side's review at `576e437c0` (Claude Opus 5.6)
Each was first shown on the code of `576e437c0`: a wrong key let an opted-out person through, a message signed 301 s ahead got 401, a slow name lookup went past the time limit, and the batch test passed with the country check taken off batches.
- Medium, wrong key: every key version has a check value, written once when it is made (`key_rotation.record_key_check`). `gate.held_keys` compares it; a missing or wrong one stops the sends. One repeated byte counts as weak. The README says why the value gives away neither key nor address.
- SNS time: judged after the signature. Signed and more than 300 s ahead is 503 with an alert; forged stays 401 whatever its time.
- A complaint, unsubscribe or hard bounce whose claim is under a lost key stays open: 503, one alert, and no mail of that company until it is applied. The stop was added because otherwise the person who complained could be mailed while the event waits.
- Country refusal: a batch test in which contacts, consents and the campaign all name Saudi Arabia, the UAE or no country.
- One deadline for the whole certificate call, name lookup and TLS handshake included.
- Checks: 1,466 passed on this machine with `cryptography` 51.0.1. 18 one-line breakages of the new code, one at a time in a copy: all turn a test red. The cut of a slow answer did not at first; its test showed that `http.client` had let go of the socket, so nothing was cut. Repaired.
- PR #1095 (`d801e05da`) is merged into the branch; both sides' rows are kept.
- `EML-004` for the country refusal: README words only, as a new code is a contract change by both founders.
- Old key versions never reach zero rows: in the README and as Q-998, open for both founders.

## Second read at `b42693d38` (Claude Sonnet 5.6: 2 Medium, 2 Low; closed by Claude Opus 5.6)
Each code point was first shown by a test on `b42693d38`: 28 new test cases fail there.
- Medium 1: the stop of the whole company is gone. A waiting event holds only the people it could be about, for what it closes by contract section 7 (table in the README). A hard bounce of a mail Seshna never sent holds nobody. A wait ends when the event is applied in any delivery, also under a new event id, or by the audited step of our own operator (`settle.py`). The measure itself is Q-1005, open for both founders.
- Medium 2: Q-729 and the subdomain part of Q-944 are open again for both founders, with a recommendation. A dated correction stands in the log of 2026-12-24.
- Low 1: an event in its first ten minutes waits and holds too when a key is lost.
- Low 2: the README and the code say what stays behind when a fetch is given up during lookup, connection or handshake.
- 1,614 passed on this machine with `cryptography` 51.0.1 (connector suite and email contract tests). 23 one-line breakages of the new code, one at a time in a copy: all turn a test red; two did not at first and got a test each.

## Third read at `75402c990` (Claude Sonnet 5.6: 1 Medium, 3 Low; closed by Claude Opus 5.6)
Five tests showed the points on `75402c990` first; all five fail there.
- Medium and two Low, by one change of design: a waiting event keeps the address it names as a hash under a key held now, and `gate.suppressed` reads it like an active entry of the list. Whoever has that address, today or later, is held, and nobody else. The row's key holds connection, mail, type and address, so an event about another recipient or of another type does not end it (`webhook._waiting_rows`, `_keep_open`).
- Taken out, as nothing needs it any more: the operator's step (`settle.py`, its tests, the table `platform_operators`), `gate.waited_for`, and the contact lists in the row.
- This allows more than before in one case: somebody whose address changed between the mail and the complaint is no longer held for marketing at the new address until the event is applied. This and a wait that never ends are what Q-1005 now asks both founders.
- An event that comes while no key is held at all names no address; the company stays stopped until it is delivered again.
- Low, check value: `record_key_check` refuses a version that has lost its check value while rows name it.
- 1,609 passed on this machine with `cryptography` 51.0.1 (connector suite and email contract tests). 25 one-line breakages of the new code, one at a time in a copy: all turn a test red; three did not at first and got a test each.

## Fourth read at `d9fc58760` (Claude Sonnet 5.6: 1 Medium, 3 Low; closed by Claude Opus 5.6)
25 new test cases were red on `d9fc58760` first.
- Medium: a founder's written decision about an event that came while no key was held can be carried out. `key_rotation.end_wait_without_key` ends that one wait: for a person in `platform_operators`, for one company, with a reference to the decision, audit row first. It refuses a row that names an address and touches no entry of the list. The table `platform_operators` is back for it. The case is point 3 of Q-1005, open for both founders.
- Low, another recipient: the row without an address goes by the event id, so only the same event ends the stop. The same event under a new id does not end it either, as the two cannot be told apart without a key; the README says so.
- Low, words: Q-1005 says when a hard bounce closes an address.
- Low, a changed address: stays as point 1 of Q-1005.
- 1,636 passed on this machine with `cryptography` 51.0.1 (connector suite and email contract tests). 24 one-line breakages, one at a time in a copy: all turn a test red.

## Check of the partner's side at `b3453d892` (Claude Haiku 5.5: RULES 42 passed, 1 Medium, Lows; closed by Claude Opus 5.6)
- Medium, a waiting event lost the time of its first delivery when the keys changed. Every way a waiting row changes was tried, nine of them, each for a complaint and a hard bounce, with the deliveries 100 hours apart and the person's address changed in between. Six lost something. The worst: once the old row's own key was gone, or the event came under a new id, the next delivery was dropped as `EML-002`. Each row names the mail now (`mail`, a hash of connection and message id), so the first time is found without any address key; the row for a new key takes it over, and what the same event closes already.
- A stop of the service in the middle of a change loses nothing: tested with the store failing before and after the new row is written.
- Low, a hard bounce kept the state of its first write: it closes the address from the first delivery at which a mailed contact has it.
- Low, repair step 6: find the person, take them out, decide, in that order. The alert and the row hold no address; the event is found at the provider by its id, which gives the alert's `dedupKey`. Whether each provider still shows it is UNVERIFIED and part of Q-1005 (3).
- Low, the reference to the decision: only its form is checked; README, code and Q-1005 say so.
- Left as it is: a row whose own key is lost stays after the event was applied, so the company is stopped until that key is back.
- 1,666 passed on this machine (connector suite 1,556, email contract tests 110), with `cryptography` 51.0.1. 20 of the new test cases fail on b3453d892. 13 one-line breakages, one at a time in a copy, from a green start: all turn a test red (two needed a new test, two showed a condition that changed nothing, taken out).
- Not checked: a real provider, a durable store.

## Check of the partner's side at `4c05dd80c` (Claude Haiku 5.5: the window is closed, 1 older Medium, 2 Lows; closed by Claude Opus 5.6)
- Medium, a valid lift did not free an address when the event had waited under a key that was lost at the moment it was applied. Every pair was tried: three kinds of row (hard bounce that counts, one that does not yet, complaint), waiting under a key or under none, applied under the same or a new event id, the row's key lost or held at that moment, no lift or a lift under three sets of keys, and five sets of keys in the end. That is 480 cases; 122 were wrong on `4c05dd80c`: in 96 a lifted address was not free, in 26 the company stayed stopped or the key could not be retired. All 480 are right now.
- The rule: an applied event ends its own rows under any key (`webhook._end_waits`). A row of the same mail and type under another event id says nothing more about the address of the entry (`gate.settled_waits`), and goes at the key change. This corrects "Left as it is" of the entry above.
- What stays closed, each with a test: an address without a lift, another person named for the same mail, a complaint next to a lifted bounce, a later complaint about the same mail.
- 6,000 random orders of keys, deliveries and lifts against a small model, outside the repo: no address open that should be closed.
- Low, audit: a hard bounce that closes its address from a later delivery on writes `optout_wait_counts` with an alert, before the row changes.
- Low, words: Q-1005 says when an address is closed: by a hard bounce, by a later delivery of an event that already counted, and while no key is held.
- Left as it is: if the later delivery under a new event id writes no entry, because the contact's own opt-in is newer, a row under a lost key stays closed until its own event comes again.
- 2,162 passed on this machine (connector suite 2,052, email contract tests 110), with `cryptography` 51.0.1. 134 of the 496 cases of the new file `test_waiting_lifts.py` fail on `4c05dd80c`. 25 one-line breakages, one at a time in a copy, from a green start: all turn a test red; one did not at first, and its test was made sharper.
- Not checked: a real provider, a durable store.

## The founders' answers and main (2026-12-27, Claude Opus 5.6; words only, no code changed)
- Eldon: "Yes to all 10" and "Yes to all 8" ([first](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649), [second](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106280903)). Partner: "yes for all as recommended", as far as their posts on [PR #1007](https://github.com/EldonsLogic/Orrery/pull/1007#issuecomment-8106137393) and [PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051#issuecomment-8106136557) name a question. The words stand in each row.
- Answered by both: Q-942, Q-944, Q-973, Q-998 (not built), Q-1005 but for one point, and that marketing to Egypt and Qatar stays off until the consent rules are clear (README). The partner's word is added to Q-939, Q-940, Q-941 and Q-943.
- Still open: the 90-day limit in Q-729 (both), the rest of Q-729 (partner). In Q-1005 point 2 Eldon's table says that one of our people clears an address that stays blocked too long. No step built today does that for a wait that names an address.
- main is taken in at `39976216d`. GitHub showed a clash in the question rows; plain git joined them, no number stands twice. main had changed nothing in the connector, so no tests were run here.
- Lows of the read at `68e72f459`, for the next slice: four, in [the review on PR #1007](https://github.com/EldonsLogic/Orrery/pull/1007).

## Tokens or cost
Unknown.

## Next step
DSC-026: when LEG-011 holds a consent answer, add that country together with its consent rule. DSC-034 needs the same refusal for messaging.
