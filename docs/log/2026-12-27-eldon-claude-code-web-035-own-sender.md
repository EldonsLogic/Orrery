# Session log: web-035-own-sender

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
A read of #1006 at 4b06bd98 left one Medium: a message from the business's own account beside an empty mark (`is_echo: null`) and the text "STOP" was taken in as a customer's. It is closed here, and `main` is merged in. Sandbox and made-up data only.

## What changed
- **The sender decides too.** An Instagram or Messenger message whose `sender.id` is the item's `recipient.id` or `entry.id` was sent by the account itself and is dropped (MSG-013), whatever its marks say. It makes no contact, no record and no revoke. A person's STOP beside an empty mark counts as before.
- **Source:** Meta names the account as the sender, and in `entry.id`, of what it sent ([Instagram webhook examples](https://developers.facebook.com/docs/instagram-platform/webhooks/examples)); on Messenger the sender of an echo is the Page ([message echoes](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/message-echoes)). Both accessed 2026-12-27.
- **Ids are read as text (second read, F1).** On Instagram and Messenger the ids of an item (`sender`, `recipient`, `entry`, message id) become text in one place, `_id` in `webhook.py`, before any comparison or key. Before, the account's own STOP passed when `entry.id` alone matched its sender and was a JSON number, and a person's STOP with a number as id was dropped. A missing, null or empty id names nobody; a boolean, a fraction, zero, a negative number or a list drops the item (MSG-013).
- **`entry.standby` is not read (second read, F3):** written into MT-68 with what follows from it; nothing was built. Source: [standby](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/standby), accessed 2026-12-27.
- **Messenger withdrawals, words only:** the contract (section 13) and the threat model (MT-68, Q-MT-21) now say plainly that a message withdrawn on Messenger keeps its words. Nothing was built for it.
- **Merge of `main`:** one conflict, `docs/decisions/INDEX.md`; both rows kept, rows compared by ID there and in `docs/open-questions.md`.

## Left open, and why
- An item with an empty or missing mark that names the person as its sender cannot be told from the person's own message. Meta's pages name the account as the sender of an echo; that a real account does so is UNVERIFIED (MT-68).
- Whether Meta sends any notice of a withdrawal on Messenger is UNVERIFIED (Q-MT-21).

- Whether Meta sends `standby` events to our app, or on Instagram at all, is UNVERIFIED (MT-68).
- WhatsApp and SMS ids are read as before: one that is no text is refused later by its type.

## Decisions
- None beyond ADR-0149, still Proposed.

## Checks
- The new test against the old code: 20 cases, all red. With the new code: 1810 connector and contract tests pass.
- Four one-line breakages of the rule (no `recipient.id`, no `entry.id`, Instagram only, an empty mark read as unknown). One stayed green at first; the test was tightened, and all four turn a test red.
- On GitHub the connector's test run now lists `test_msg_send_once.py` too (`.github/workflows/tests.yml`, a shared path); the run had refused the unlisted file.

- Ids as text: the new tests failed first against the old code. One existing case (`{"id": 5}` names nobody) now uses 5.0, because 5 is an id now. Old code: 43 red. New code: 1899 connector and contract tests pass. Seven one-line breakages of the rule, one at a time: each turns a test red.

## Tokens or cost
Unknown.

## Next step
A model line that took no part in the change reads it from the merge commit on. #1017 is brought up to `main` separately.
