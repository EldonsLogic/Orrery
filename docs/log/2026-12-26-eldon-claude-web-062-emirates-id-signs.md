# Session log: web-062-emirates-id-signs

Date: 2026-12-26
Author: eldon
Tool and model: claude / claude-opus-5-6
Plan IDs: WEB-062

## Summary
#1093, the open points of the second read at d9eac5f4: an Emirates ID is now taken out with any signs or gaps between its digits, the two texts say what code finds and what it does not, and the two numbers of ADR-0175 are pinned.

## Files touched
- `services/discovery/interview/catalog.py`: `_PERSONAL` also finds 784 and twelve digits with commas, colons, brackets, long gaps and the like between them, when the year begins with 19 or 20, and full-width digits. The old forms are found as before.
- `services/discovery/tests/interview/test_personal_number.py`: the new forms in four scripts, numbers that stay, long texts.
- `services/blueprint/tests/test_accepted.py`: 500 digests and 8 seconds. The second value is read from the text of `services/studio/online_practice.py`.
- `services/discovery/README.md`, ADR-0139 (Proposed): what is found and what is not.

## Tests
- All of `services/discovery` (3,094 and 494) and `services/blueprint/tests` (4,769) passed, and all 5,099 of `services/studio/tests`.
- Each rule of the pattern and both numbers were changed once; a test went red each time.

## Decisions
- When a list of amounts reads like an ID (784 first, then 19 or 20, 15 digits in all) it is taken out: code cannot tell them apart, and the chat says that it took a number out.

## Next step
WEB-062: a read by another model. Still open from the third read of #1091: a greeting in front of a company name (`services/studio/naming.py`, `sector.py`).

## Later the same day: the second read at f9687d9c (claude-opus-5-6)
- A number in front that begins like an ID (784, then 19 or 20) used up the 15 digits and left the end of the real ID in the text. `without_personal` now looks at every 784 and takes out what overlaps as one.
- "12,784; 20,000; 15,000; 30,000" still becomes "12,…,000": the same digits can be an ID behind the number 12, so code does not keep it. The README and ADR-0139 say so.
- The note of an owner's decision goes through the same function in `owner_approval/flow.py`, before the record is sealed. The limit of 1,000 characters is checked on the note as it was written. The seal, the digests and the fields of the record are as before.
- The 8 seconds of ADR-0175 are pinned as the exact line in `test_accepted.py`, and as a value in `test_online_practice.py`, which runs for a change of the studio alone.
- README and ADR-0139 (Proposed) name what is not found: two IDs in one piece, one split over two messages, digits of other scripts, letters or raised digits in between.
- A random test outside the repository, 1.6 million texts with IDs in four scripts among other numbers: no ID and no last eight digits of one were left. 100,000 characters are read in under 0.05 seconds.
- Each new rule was taken out once and a test went red.
- Cleaning the note again after the mask also closes an older fault: a note with "e", a zero-width joiner and a combining accent was sealed in a form that `_fold` refuses to read back (OA-009).
- Passed: `services/discovery` (3,156 and 494), `services/blueprint/tests` (4,769), `services/studio/tests` (5,101), `evals/tests` (620); the changed test files once more after their last edit.

## The two Lows of the read at 3e0b933c (claude-opus-5-6)
- Cleaning deletes some line breaks and all invisible characters. That glued a digit to an Emirates ID, and the ID stayed readable in the sealed note ("Floor 3", U+2028, the ID). Now a line break of any kind in a note becomes a space, and the ID is looked for before the cleaning as well as after it.
- `without_personal` itself keeps apart what a deleted character separated, so the chat (which runs it on the message as it was typed) and `hide_registration` are closed too. `clean_untrusted` and the values of the plan keep a vertical tab, a form feed and U+0085 as a line break.
- A note that is over 1,000 characters once it is cleaned and masked is refused (OA-001) and nothing is sealed. Before, "a" 998 times and three more characters were sealed and could not be read back (OA-009).
- Seals, digests, field names and the read path are as before; a note that was readable stays readable.
- Limits that stay: `tell` and `answer` delete invisible characters before they look, so a host has to run `without_personal` first (the demo host does); a digit typed directly beside the ID; what ADR-0139 lists.
- An instruction with a vertical tab, form feed or U+0085 inside a word is read as two words now, as with any other line break.
- Tests first: 38 of the new cases were red at 3e0b933c. Each of the 13 changed places was broken once and a test went red. Random notes outside the repository (860,000): no ID left, none unreadable.
- Passed: `services/discovery` (3,212 and 494), the 2,690 studio tests of the chat, the plan and the approval, `services/blueprint/tests/build_state` with `test_accepted.py` (276), `evals/tests` (620).
