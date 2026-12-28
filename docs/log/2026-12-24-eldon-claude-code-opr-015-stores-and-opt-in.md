# Session log: opr-015-stores-and-opt-in

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-015

## Summary
The channel has durable stores, a way to link a phone to a person and to end that at once, and an inbox as the way out. Nothing is switched on and no real adapter exists.

## Brief given to the model (ADR-0031)
"Row OPR-015 (reminders and messages from the assistant to a person's phone; Tier 3 where consent, identity or tenant separation is touched). Read section 13 of the design, `services/operate/channels/`, and #518, #666, #745, #918 with their open Lows. Build: (a) the durable stores in the pattern the other services use (PostgreSQL adapter with tenant separation, in-memory twin, the same contract tests for both); (b) the opt-in and binding of a phone to a person (proof that the phone belongs to the signed-in person, one-time and short-lived, STOP and withdrawal win at once, a leaver loses the binding); (c) the inbox as the way out when a message cannot be sent, and links that open only for the signed-in person; (d) the open Lows. The push and WhatsApp adapters need accounts and keys: leave them and list exactly what is needed. No real number or account anywhere."

## Files touched
- `services/operate/channels/`: `migrations/0001_channels.sql`, `postgres.py`, `people.py`, `phone.py`, `inbox.py` (new); `service.py`, `ports.py`, `models.py`, `errors.py`, `templates.py`.
- `services/operate/tests/channels/`: five new test files, `channels_pg.py`, the doubles in `fakes.py`; three old tests follow the new port signatures.
- `web/app/messages/{en,ar}.json`: consent texts, the code message, 15 refusals (Arabic not reviewed by a native reader).
- `.github/workflows/tests.yml`: the store tests on a PostgreSQL 17 container; `services/operate/requirements.txt`, `NOTICE.md`, licence register: asyncpg.
- ADR-0151 (new, Proposed), ADR-0143 (partner's yes, what is built), section 13, `services/operate/README.md`, the plan row.

## Decisions
- [ADR-0151](../decisions/ADR-0151-channel-stores-and-phone-link.md), Proposed.
- The partner's yes to ADR-0143 is recorded there (PR #918, 2026-12-24).

## Questions for the founders (in the PR, with a recommendation)
1. Does a new version of the consent text need a fresh consent?
2. Does "sign out everywhere" also unlink the phone? Built as yes. The ordinary sign-out must then end one session only.
3. May one number belong to people in two companies (design question 1)? Built as no.

## Review of PR #1016 (Claude Sonnet 5.6, at 806e65b3): 3 Medium, 8 Low, all closed
- A repeated STOP leaves its audit row; a number moves only when its holder left or unlinked it; a lost role ends the link, asked at every message.
- The right code after a leaver's number was freed counts; a repeated call gets the first answer; a unit is given back after an exit in `reserve`; a link that may exist without its row is logged; Arabic digits are read; a code that did not go out does not count for the day; an inbox that cannot be written leaves audit rows; parallel sends are tested through the whole service; what is left is listed in full.

## Re-check of PR #1016 (Claude Sonnet 5.6, at 36b548ff): 1 Medium, 3 Low, 2 wishes
- Medium, a mistake of the first round's fix: a refused code counted for nobody, so one member could make the provider try without end and use up the company's month. Now every try counts for the person, only what is or may be out is paid for, and one person may use at most 20 percent of the month.
- A STOP names who held the number at that time, or nobody. The guard without a test has one. The list of what is left is longer.
- A STOP while the audit is down ends the link and raises, so that the provider sends it again and the row is written then: a few lines, so it is built and not on the list.
- A question to the identity service has 2 seconds, and no answer means no message.

## Second re-check of PR #1016 (Claude Sonnet 5.6, at 6ab9ee13): 1 Medium, 1 Low
- Medium, a mistake of the time limit from the round before: the 50 open questions had no share for each company, so one company whose directory hangs stopped the reminders and the withdrawals of all. Now a company has 10 of the 50. The first try refused the eleventh question at once, and the older test of 200 parallel sends showed that this refuses the messages of a healthy company as soon as eleven come at once; so a question waits for a place, unless the questions that hold them are overdue, and is refused when its 2 seconds pass.
- A withdrawal asks the identity service nothing any more: the verified session is enough to take rights away. A STOP never asked.
- Low: that the provider sends a STOP again after an error is now a condition before any real message in section 13.

## Third re-check of PR #1016 (Claude Sonnet 5.6, at 7745baed): passed, 1 Low, words only
- The ADR promised that a company with many reminders at once loses none. The wait counts inside the 2 seconds: with 0.3 s for each question, 40 of 100 at once were refused in the reviewer's run. Corrected here, in the ADR and in the PR.
- Section 13 names what the HTTP route for a withdrawal needs.

## Checks
- The channel tests ran on GitHub and on a throwaway PostgreSQL 17 on the Mac, which is deleted. No Docker on the Mac.
- 77 guards were taken out one at a time in a copy. Five were missed by every test: the row locks of the budget, of a code and of a link, a consent row changed without revoking it, and an extra connection setting. Each has a test now, and the tests of calls that overlap make them meet on purpose instead of by luck.
- After the review: all 918 channel tests pass on the Mac, those of the stores on PostgreSQL 17 too, and 35 guards that are new or changed were taken out one at a time: each turned a test red (three more are in a last run; its result is in the PR). The first try had a mistake in a test double and failed.
- Found while closing the review: a code that did not go out and does not count would have given a guesser new codes without end while a provider is down. A code that was tried now counts.
- The first run on GitHub found a mistake of this change: after an exit in the audit sink a lost row was not handed to the alert. Fixed.
- After the re-check: all 951 channel tests pass on the Mac, those of the stores on PostgreSQL 17 too. The loop, the outage and both together run from two processes with their own connections. 33 new or changed guards were taken out one at a time, and each turned a test red.
- The new tests were written together with the change, so the old behaviour was put back into a copy to see that they notice it: 14 fail with the old limits, 3 with the old STOP, 5 without the time limit.
- After the second re-check: the new tests were written first and failed on 6ab9ee13; now all 959 channel tests pass on the Mac, those of the stores on PostgreSQL 17 too. 14 new or changed guards were taken out one at a time; the result is in the PR.
- Not checked: a managed database service, a failover, load, the real key service, and the Arabic by a native reader.

## Next step
OPR-015 stays `doing`. What is left is the last paragraph of section 13 of the design.
