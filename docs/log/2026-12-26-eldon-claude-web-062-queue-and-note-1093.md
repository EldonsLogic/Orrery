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
- Passed, all on the final code: `services/studio/tests` (5,110), `services/discovery` (3,223 and 494), `services/blueprint/tests` (4,769), `evals/tests` (620), `contracts/tests` (1,362).

## Limits that stay
- Two numbers side by side with only spaces or a line break between them can be taken out as one ("Floor 3", a line break, a phone number). In the chat only spaces do that.
- An e-mail address that holds an Emirates ID loses the ID only: "sara.…@example.com" stays, as in the chat.

## Decisions
- None new.

## Next step
WEB-062: the read of this commit by another model.
