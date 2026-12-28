# Session log: web-035-stop-without-id

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
A STOP whose message id names nothing revokes again for its sender, and the rule for such ids is now one for Instagram, Messenger, WhatsApp and SMS. It corrects the round before this one, which had dropped the STOP on Instagram and Messenger. Sandbox and made-up data only.

## What changed
- **One rule for four channels.** A message id that is missing, null, blank (empty, or only white space) or no id at all (a boolean, zero, a fraction, a list) names no message. The message is dropped with its alert and audit record (MSG-013) and is never a repeat of another one.
- **The STOP in it counts.** It revokes for its sender on every channel, as any STOP does; the alert stays. Its own repeat adds nothing.
- **How it is told apart (`_stop_id` in `webhook.py`):** our own hash of sender, words and time stands in for the id. Without a usable time, the last own opt-in of whoever holds the number is in it too, and the time of the notification on Instagram and Messenger, so a STOP after a new opt-in counts again.
- **What is kept:** the record that the revokes name, with hash and flags, without the words. No object is handed on and no reply window opens.
- **A word that gives consent opens nothing** when its message id names nothing.
- **WhatsApp and SMS before:** `_wa_change` and `_events_sms` took `""` as an id. The second message with one on the account, also another person's, was taken for a repeat without an alert. A STOP, then the person's own opt-in, then a second STOP: the second one was skipped and marketing stayed granted. With a missing or null id the STOP was dropped. All of this is on `main` too.
- **Delivery notices** of WhatsApp and SMS without a usable message id are dropped with an alert; the good ones beside them count.
- **A number as id** on WhatsApp and SMS is read as its text, as on Instagram and Messenger since cf27af689.
- **Words:** contract section 8 item 2 and section 13, validator rule 53, ADR-0149 point 8, threat model MT-68 and MT-T68, the connector's README.

## Left open, and why
- Two STOPs of one person with the same words, both without id and usable time, and an opt-in sent between them that arrives after both: on WhatsApp and SMS they look like one. The opt-in then stands. No provider is known to send this (UNVERIFIED).
- **A send key can stay "in progress" (Low, real, not changed):** a process that stops between claiming the key and the provider's answer, or a store that fails while the key is given back, leaves it so. Later sends with that key are refused without an alert. Nothing goes out twice; a new send with its own key works. Clearing it needs a further state of the key, with DSC-034.

## Decisions
- ADR-0149 (still Proposed) has the rule as its point 8; the versions are point 9.

## Checks
- New tests first: 187 cases red on the old code (dd15845fa). Now 3003 pass at 664a08f25 (connector, contracts, event types, modules).
- Sixteen one-line breakages of the rule, one at a time: each turns a test red. One needed a new case first: STOP, opt-in and STOP again within two minutes.
- Times that are no time (a lone surrogate, NaN, a very long number, a list) beside a STOP without an id: it revokes in every case tried, and its repeat adds nothing.
- Not run here: web tests and the other services; GitHub runs them.

## Tokens or cost
Unknown.

## Next step
A model line that took no part in the change reads dd15845fa to the new head. #1017 takes the new head.
