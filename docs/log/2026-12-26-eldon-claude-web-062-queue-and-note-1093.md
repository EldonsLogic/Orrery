# Session log: web-062-queue-and-note-1093

Date: 2026-12-26
Author: eldon
Tool and model: claude / claude-opus-5-6
Plan IDs: WEB-062

## Summary
#1093, the security read of the joined online demo: the queue that makes practice companies ahead can no longer stop for good (Medium), the note of a decision goes through the mask of the chat, and an Emirates ID is taken out before the mask in the two places that did it the other way round (Lows).

## The queue (`services/studio/online_practice.py`, class `Ahead`)
- The fault: a visit that asks for its company moves it to the front of the queue, and nobody was woken. When the one now in front had just looked and gone back to sleep, everybody slept, and every judge in the queue read "being made" until a restart. A loop on the real class with fake work, outside the repository: 3 stops in 34 rounds before, none in 3,000 after.
- `ready` wakes all who wait when it moves somebody. A wait that fails itself takes its entry out and wakes the next.
- What the waiting condition reads, and why each change is safe:
  - the work begins: nobody else may go then, so nobody has to wake;
  - the work ends, also with an exception, a refusal or a space that was closed: the same step clears it and wakes all;
  - a new entry stands last, so it puts nobody else in front, and it looks for itself before it sleeps;
  - an entry leaves: when its work begins, or when its wait fails, and both wake all;
  - `asked` changes in `ready` only, which wakes all;
  - a space that is closed or started again keeps its entry; its turn comes, `_ahead` finds it closed and ends at once;
  - the process ends: the threads end with it and the queue is only in memory. The first visit makes the company.
- No time limit on the wait: looking again every few seconds would turn a missed wake-up into a delay that no test and no log shows.

## The note and the Emirates ID
- `owner_approval/flow.py`: both looks for an Emirates ID as before, then the mask on the cleaned note, then cleaned again. What the mask finds is shown as "…", which is never longer, so hiding an address cannot push a note over 1,000 characters. The limit counts for the note as written, cleaned and masked. Seals, digests, field names and the read path are as before; a note sealed earlier stays readable.
- The mask runs on the cleaned note only. Before the cleaning it can take a part of an ID that is whole only afterwards.
- `demo_ai.py` and `sector.py`: `without_personal` before `mask`, which reads one line at a time and left "784 1990" of an ID on two lines. `DemoAI.mask` does both, so `free_text.tell` has the same order.
- `flow.py` appends `services/operate` to the import path, last, as `component_request/policy.py` does.

## Tests
- Written first and red before the change: 2 for the queue (the threads are put in order with events), 9 of the 11 for the note (the other two hold what has to stay), 4 for the kind of business, 3 for the AI connection. Each of 11 rules was broken once and a test went red.
- Random notes outside the repository: 264,000 all came out as clean text, which `_fold` reads back. In 495,000 with a phone number, an e-mail address, an IBAN or an ID planted, one stayed visible that the chat hides: a point and up to three digits behind a number read as an amount.
- Passed at the first commit of this log: `services/studio/tests` (5,110), `services/discovery` (3,223 and 494), `services/blueprint/tests` (4,769), `evals/tests` (620), `contracts/tests` (1,362).

## Limits that stay
- Two numbers side by side with only spaces or a line break between them can be taken out as one ("Floor 3", a line break, a phone number). In the chat only spaces do that.
- An e-mail address that holds an Emirates ID loses the ID only: "sara.…@example.com" stays, as in the chat.

## The review of 2026-12-26 at c2f02538 (three points)
- F1, a wrong amount: at a question for a number, "12,784, 1990, 1234567, 1" was cut to "12,…", and 12 was stored as the confirmed answer. Seen on both hosts, with and without the AI, with commas, colons, brackets, spaces and dots, in English and Arabic digits. Now nothing in a message that held an Emirates ID is an answer (`apphost.py`, `_turn`). The chat says what it left out, that it did not read the answer, and asks the same question again. A real answer beside an ID has to be sent again on its own; until now it was read. When a list waits for a yes, a yes beside an ID confirms nothing.
- The other half of the proposal, no ID right after a digit and a thousands sign, is left out: of 60,000 random IDs, the 15,000 behind a number such as "12," would all have stayed readable. As it is, none of the 60,000 does.
- F2: ADR-0139 and the studio README name both limits. Only a note that the cleaning itself lengthens uses up the one-time code; one that is too long as written is refused before that (tried on the demo host).
- F3: the open question of ADR-0174 is Q-989.
- 40 host tests, all red before the change.
- Passed after this change: `services/studio/tests` (5,148) and `services/discovery` (3,223 and 494).

## Decisions
- None new.

## Next step
WEB-062: the read of this commit by another model.
