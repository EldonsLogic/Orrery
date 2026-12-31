# Session log: web-061-links-adapter-fix-round-3

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W48, for the coordinator)
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The answers to the partner side's first read of #1204 (three Mediums, eight Lows). The payments contract now says what the gateway relies on, one question goes to both founders, and the stuck alert goes out once and reminds once a day. Nothing is live.

## Files touched
- `contracts/connector-payments.md` 0.2.0: section 3.1, the checkout behind a public pay link. `contracts/README.md`: the version. `contracts/tests/test_payments_contract.py`: one line, the version it pins (allowed by the coordinator, because the file is outside this PR's first list). The schema stays at 0.1.0.
- `services/gateway/public_links/`: `ports.py` in the words of the contract; `adapter.py`, text only; migration 0002 in place, which no database has run; one line of 0003.
- ADR-0190, still Proposed: points 10 and 11, the open question, consequences, the removal of a company.
- `docs/open-questions.md`: Q-1035. `docs/PLAN.md`: one sentence in DSC-023, the row that builds the payments service.
- Tests of both PostgreSQL files.

## Decisions
- **M1, M2:** the state answer, what a new key and a changed amount get, and what `ended` promises are in the contract, the port and the ADR in the same words. `AmountTests` is named in all three as the check a real service has to pass. It got a case for a payment that is being confirmed when its checkout expires.
- **M3 is not decided.** Q-1035 has three answers with what follows from each. No real pay link goes out before both founders have answered.
- **L1, L2:** the store gives the alert to one caller only, for a minute; once it is sent the checkout is quiet for a day, then a failure raises it again. An alert that got lost comes again after the minute. One failure that no second click follows still raises none; the ADR says so and why.
- **L3** stays: each of the other alerts names a link a person has to look at, so nothing is held back in the gateway. Grouping belongs to what brings them to a person; the ADR says so.
- **L4, L5:** the head of 0002 says what to do with an actor that is no id, the order of the deploy, and the way back, which is one REVOKE and keeps the tables. A test runs that line as it stands.
- **L6:** the ADR and the contract say that a withdrawn link or a removed company ends no checkout. The steps for a company start with a query that lists the ones to end; a test runs it.
- **L7** stays: the gateway cannot end a call from outside. The contract forbids it, and #1205 limits how many calls wait at once.
- **L8, a correction of the log of round 2:** it says the README line on removed contacts is "as decided on #1205 (comment 8238871055)". The coordinator decided that on Eldon's general word, and Eldon has not read it.

## Checked
- Throwaway PostgreSQL 17 on the Mac: 86 tests of the public links pass, the new ones for changed behaviour were red first. 16 rules broken one at a time in scratch copies, each turned a test red.
- 30 seconds of clicks on three links of one invoice from six callers, with lost answers and changing amounts (22,202 calls): never two payable checkouts, no fault of the store.
- The three migrations as an owner without superuser rights, over a row with a free-text actor: 0002 stops and changes nothing, goes in after the repair, and stops at a second run.
- 1,506 contract tests, `check_contracts.py`, docs, hygiene, secrets, lanes, plan independence, trail.
- Own security read of the diff: what a link of another company can count or quiet, the order of locks, a lost alert, rights and search path of the changed functions.

## Not checked
A real payments service: `ended` is untested against one. A real host, load beyond the above, that an alert reaches a person.

## Tokens or cost
Unknown.

## Next step
WEB-061: #1205 is joined with this head. Both founders answer Q-1035; the partner's side reads this round.
