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

## Tokens or cost
Unknown.

## Next step
OPR-015: the text for `channels.errors.outcome_unknown` (en, ar), the store behind `SendGuards` with the reviewed push hosts, then the first real adapter with its redirect test.
