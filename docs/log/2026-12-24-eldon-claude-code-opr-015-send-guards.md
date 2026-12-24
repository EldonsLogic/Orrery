# Session log: opr-015-send-guards

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-015

## Summary
OPR-015 slice (Tier 3): the guards that run before a channel adapter is called. A push host must be on the stored allow-list, an address must fit its channel, and a send has a bounded time that ends as an unknown outcome. Checked first on origin/main (632b24441), all pull requests and branches: nothing did this yet.

## Files touched
- services/operate/channels/service.py: `check_address`, `_push_hosts`, `_send_limit`, `_send` (own thread, one decision under a lock, late answers), required `guards` port
- services/operate/channels/ports.py: `SendGuards` port; adapter contract (`follows_redirects`, `TimeoutError`, one send); binding address contract
- services/operate/channels/errors.py: `OUTCOME_UNKNOWN`, fixed `detail` words for the audit row
- services/operate/tests/channels/test_channels_send_guards.py (new, written first), channel_helpers.py, fakes.py; three older tests now use real address forms
- docs/product/opr-015-messaging-channel.md: section 13, last paragraph

## Decisions
- A late acceptance adds a `sent_late` row and charges its real cost: dropping it would leave the budget below what the provider charged (line-by-line decision of 2026-12-05). A late error adds nothing.
- One malformed entry refuses the whole allow-list.
- Refusals reuse the codes `no_binding`, `store_unavailable` and `adapter_failed`, whose text exists in both languages; the audit row carries a fixed `detail` word.

## Checks
- Broken on purpose, 33 ways, in a copy outside the repo: the channel tests failed every time.
- The guard tests ran 24 times, 12 at once: all passed.

## Review fixes (same day, second push)
The security review of the first push (claude-sonnet-5-6) passed under RULES 42 and asked for fixes: 3 Medium, 8 Low, 4 nits. Every fix has a test that failed first or fails on a deliberately broken version.
- Push hosts: the stored list may hold `.notify.windows.com` and `.push.apple.com`, fixed in code and matched on the dot. Both vendor pages were read again (2026-12-24). The founders' agreement is open.
- Sends in flight: one counter per channel and company, taken before the claim and given back when the send's thread is done. 50 per process and channel, 10 per company. It replaces the count of overdue sends.
- A redelivery of a claimed event is `duplicate` whatever stops it now (`ClaimStore.is_claimed`, new on the port).
- An unknown send shows its reserved unit as `units_reserved`; a late acceptance charges only what is above it.
- A stored limit is 1 to 10 seconds; only our own refusals write a `detail`; `%` is out of the email check.
- web/app/messages: `channels.errors.outcome_unknown` (new) and `duplicate` (corrected), both languages. For the native reader: both Arabic sentences.
- Tests on limits use an event that decides by rule instead of the clock, so they pass on a slow machine.

## Text fixes (same day, third push)
Second review (claude-sonnet-5-6) of 0afeb178: RULES 42 pass, four Lows and two nits, all text, put in by claude-sonnet-5-6.
- Correction to "Every fix has a test" above: the copy of the stored push list has no test, and neither have the time bound on `SendGuards` and the library timeout classes (both contract text only).
- Correction to "`duplicate` whatever stops it now" above: that holds where the refusal would otherwise be `adapter_failed`, `lint_failed`, `template_unavailable` or `store_unavailable`; any other refusal keeps its own code.
- `channels.errors.store_unavailable` now says "Nothing was sent this time", both languages. For the native reader: the Arabic sentence.
- `ClaimStore.claim` raises only when nothing was written: a duty of the durable store.

## Tokens or cost
Unknown.

## Next step
OPR-015: the founders' answer on the two vendor suffixes, the store behind `SendGuards` with the reviewed push hosts, a durable `ClaimStore`, then the first real adapter with its redirect and timeout tests.

## Line-by-line items and partner round 1 (fourth push)
claude-sonnet-5-6, from Eldon's line-by-line draft (items 34, 29, 49, 75) and the partner's round 1 review of 3bda75dd (M1, L1 to L6). Tests first: 23 failed on 3bda75dd's code. The tests for 49, 75, L4 and the kept-claim cases hold there and fail on deliberately broken copies.
- Never called means given back: a send thread that did not start, an exit before it began, or an exit during the attempt audit now returns the claim and the reserved unit. A started thread that has not begun when the time limit ends stays `unknown`.
- A host over 253 characters refuses. ADR-0143 (Proposed) adopts design section 13 and lists what is owed; it takes the place of item 11's sentence. Design and port texts name DNS resolution, thread safety, `ContextVar` and where the plain number is opened.
- 2,000 parallel calls with random faults, three seeds: nothing sent twice, nothing lost, every place back once. The same script on 3bda75dd: 259 channel sends lost as `duplicate`.

## Second read, six Low points (fifth push)
claude-sonnet-5-6, from the second read at 3deb994b (claude-opus-5-6): S1 to S6 and the ADR half of line-by-line item 5. Tests first: the S3 test failed before the log line; the S6 test fails with the two lines that raise the second exit removed.
- A claim that cannot be given back now writes one CRITICAL line with the company, event and channel (S3).
- New test: a stop that arrives only during the give-back of an ordinary refusal goes up (S6).
- Texts: whose claim `release` removes (S1), one caller at a time on redelivery (S2), when a claim stays (S4), the clock and the adapter on the send thread (S5). ADR-0143 no longer lists the vendor suffixes as owed.
