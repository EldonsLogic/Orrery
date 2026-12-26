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
