# Session log: web-062-walk-pages

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
The page findings of the judge walk of the online demo (F2, F4 to F7, F10 to F17, F20 to F22), stacked on `web-062-demo-pages` (#1072).

## Files touched
- `web/app/src/`: approval page (dirham sentence, practice-system sentence), plan page (settings hint, holiday zero form), tools page and texts, sign-in (language switch first), phone rules (dock height, card names), staff sample pages (names, plain words, price list), import confirm, export, busy heading.
- `web/app/src/walkFindings.test.tsx`: one check for each finding, red before the change.

## Decisions
- None. The planned price is unchanged.

## Found while reading (F6)
- The 24 actions marked `notAsked` are refused by the Tool API's call service (`services/operate/toolapi/calls.py`, `_gate` reads `approval.agent_required`), run against the trading fixture: all 24 gated. Only the chat runtime's own first check does not ask. No step that asks a person and then runs the action exists.
- The comment in `services/studio/practice/tool_list.py` ("at R1 it would run without it") does not hold against `calls.py`; the file is outside this branch's scope.
- The component request page showed a message key in place of its plain-text note (`<U+XXXX>` read as a tag); fixed.

## Tokens or cost
Unknown.

## Next step
WEB-062: F1, F3, F8, F9, F18, F19 and F23 are not page changes of this branch.
