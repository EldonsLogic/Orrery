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

## Seen in the browser
The built pages served by the demo service at `f06837a57` with its stand-in AI: 320, 375 and 1280 px, English and Arabic, light and dark. Two causes showed only there: the table header painted over the file row's reason card, and a payment card named no side when its first link was empty. Both fixed with a check seen red. The import's last step was not opened.

## The pages for the service half (#1091)
The approval shows the service's words for `plan_not_ready` and `no_effect`, with a link to the chat; OA-015 says nothing was approved; an unchecked part has its own sentence; the chat has the `no_number` button; departments are the ones the plan holds; the busy heading no longer repeats the service's sentence. The page says nothing about working week, hours or financial year where the plan has none. This needs #1091.

Tried with #1091 merged into the demo's service in a throwaway copy: a Saudi company with no VAT number, chat to approval, English and Arabic, 375 and 1280 px, stand-in AI, approved each time. That merge conflicts in one import line of `services/studio/online.py`. The `plan_not_ready` and `no_effect` answers are not reachable on this path and are checked by test only.

## Tokens or cost
Unknown.

## Next step
WEB-062: F1, F3, F8, F9, F18, F19 and F23 are not page changes of this branch.
