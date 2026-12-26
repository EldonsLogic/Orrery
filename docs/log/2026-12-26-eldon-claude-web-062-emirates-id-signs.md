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
