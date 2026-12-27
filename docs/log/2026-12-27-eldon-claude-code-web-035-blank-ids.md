# Session log: web-035-blank-ids

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
The second read of #1006 at cf27af689 left one Medium: a blank message id counted as an id, so one person's message hid another's. It is closed for Instagram and Messenger, and `main` is merged in. Sandbox and made-up data only.

## What changed
- **A blank id names nobody.** `_id` in `webhook.py` gives None for an empty id and for one of only white space, as it did for null. So a message, a withdrawal or a delivery notice without its message id is dropped with an alert (MSG-013), a blank sender is no person, and a blank `entry.id` still loses no STOP. White space means what Python's `str.strip` removes. An id with spaces around other characters stays as it was sent.
- **The case of the read:** two people write to one account, both with `mid: ""`. Before, the second message was taken for a repeat of the first, without an alert, and its writer could not withdraw it.
- **A STOP with a blank message id is now dropped with an alert**, as one with a null id already was. Before, it revoked. Meta's examples always show an id.
- **Words:** the contract (section 13), validator rule 53 and the threat model (MT-68, MT-T68) say that ids are strings on the wire, are compared and keyed as text, and what a blank one does. Sources: [message echoes](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/message-echoes) gives the type string, the [Instagram examples](https://developers.facebook.com/documentation/instagram-platform/webhooks/examples) show quotes; both accessed 2026-12-27.
- **Rule 53 in the coverage map** now names its tests of ids and own messages too.
- **Merge of `main` (7fbad8c0f):** one conflict, `docs/open-questions.md`; Q-1009, Q-1010 (this branch) and Q-996, Q-997 (`main`) are all kept. Rows compared by ID.

## What was looked at and is right
- **Repeat key, withdrawal and its mark count for one channel account, and an account belongs to one company.** Three Instagram accounts of two companies behind one app secret, with the same message id and the same sender: three messages, and each withdrawal reaches its own. The tests were green on the old code too. Taking the account out of the key, the mark or the search turns them red.
- **Number ids from before:** none was ever stored. The code on `main` and at 31529b8d9 drops a message, a sender or a delivery notice whose id is a number (MSG-013), before the store. Since cf27af689 they are stored as text.

## Left open, and why
- **WhatsApp and SMS take a blank message id as an id, on `main` too:** the second message with one on the same account is taken for a repeat, without an alert. Not changed here: a STOP with a blank id counts there today, and refusing it would lose it. Named in the connector's README.
- Inside one account the key is the message id alone, as section 8 of the contract says. It rests on the provider giving each message its own id; Meta's pages read here do not state it (UNVERIFIED).

## Decisions
- None beyond ADR-0149, still Proposed.

## Checks
- New tests first: 21 cases red on the old code. Now 2513 pass (connector, contracts, event types, modules).
- Eleven one-line breakages of the rules, one at a time: each turns a test red.
- Not run here: web tests and the other services; GitHub runs them.

## Tokens or cost
Unknown.

## Next step
A model line that took no part in the change reads it. #1017 takes the new head.
