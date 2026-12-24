# Session log: web-062-whole-conversation

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Opus 5.6
Plan IDs: WEB-062

## Summary
The demo chat shows the visitor's whole conversation again after a page change or a reload, in both languages. No PR is open.
- `GET /v1/demo/conversation` returns the messages of the cookie's own space; `/v1/demo/session` now says only whether the visitor is signed in. Cap: the latest 100 messages and 40,000 characters; the screen says so when older ones are gone.
- The conversation is stored inside the space's answers row, so Start again and the 30-day deletion cover it. Phones, emails, IBANs and long numbers are hidden before storing; the screen shows "[hidden]". A message naming the engine is left out.
- If the conversation cannot be read, the page says so; an empty chat would look like lost words.
- Host check wording: a PASS proves that the proxy waits for slow requests; reply buffering, the connection cap and the container's own address are checked by hand.
- CI installs `gunicorn==27.0.1` in the studio job, so the slow-visitor and proxy-check tests run there.
- Flaky `test_a_foreign_origin_is_refused`: the local demo host (`apphost.py`) refused before reading the body and closed, which resets the connection. With a pause between headers and body, 300 of 300 requests failed before the fix and none after. It now reads the bounded body first.

## Files touched
- `services/studio/online.py`, `apphost.py`, `check_proxy.py`, `README.md` and tests
- `web/app/src/demo/api.ts`, `web/app/src/components/chat/ChatScreen.tsx`, `ChatView.tsx`, `web/app/messages/*.json` and tests
- `.github/workflows/tests.yml`: one install line

## Decisions
- None new. ADR-0140 item 6 lists what is stored and should also name the conversation; it was outside this session's paths.

## Checks
Studio suite five times in parallel, discovery suite, web tests, lint, types, docs and hygiene checks. Browser, local build without AI: Arabic at 1280 px, English at 375 px, page change and reload.
Not checked: a real host, the real AI, a native reader for the two new Arabic lines, a screen reader.

## Tokens or cost
No paid AI call.

## Next step
WEB-062: security review of the conversation route, then the checks on the real host in `services/studio/README.md`.

## Follow-up: merge of main and ADR-0140 item 6
Tool and model: claude-code, Sonnet 5.6. Plan ID: WEB-062.
- Merged `origin/main` (PR #896) into the branch; no conflicts.
- ADR-0140 item 6 now names the stored conversation: what it holds, its cap, who it is served to and when it is deleted. Disk encryption and host backups are UNVERIFIED until the host is set up.
- Host check wording from the independent read of 2e636a47a: already in README and `check_proxy.py`; no change.

## Follow-up: first chat screen on a phone, and the approval page
Tool and model: claude-code, Opus 5.6. Plan ID: WEB-062. Shared product components changed; the demo has no copies.
- Chat: at 375 px the example buttons sit clear of the message box; on short windows (200% zoom) the box is part of the page. The empty box follows the page direction, typed text keeps its own.
- Approval page: a short summary with a link to each part, then the decision, then the whole plan. Decision heading at 375 px: y 15,631 before, 1,223 after (Arabic 17,135 and 1,243). At 1280 px: 550 before, 374 after (Arabic 586 and 402); the form is in the page instead of an inner scrolling box.
- After approval the title says "Your plan is approved", focus moves to it, and "Try your plan" comes first.
- Kept: `decide.ts`, the server, the three confirmations before Send, a new code per decision, and every notice before the button. Items with details fold; all of them open when the owner picks Approve. The code stays after the confirmations because it is short-lived.
- The side panel that stayed in view on wide screens (WEB-029 design pass) is replaced by this order.
- Page length at 375 px: 12.8 screens in English and 13.6 in Arabic (19.8 and 21.6 before). The rest is mostly the assumed lines, which the owner must check, so they stay in full.
- Checks: web tests 1,713, web script tests 273, studio tests 452, lint, types, docs and hygiene. Browser walk with scripted AI in English and Arabic, 375x812 and 1280x800, light and dark: axe found nothing on the chat, approval and approved screens. Keyboard focus is never hidden at 375, 1280 and 640x400 (200% zoom).
- Seen, outside this task: in the product build axe reports `label-content-name-mismatch` on the workspace switcher.
- Not checked: a native reader for the new Arabic lines, a screen reader, a real phone, the real host and AI.

## Follow-up: review fixes on the approval page, and a discount and a purchase order in "Try your plan"
Tool and model: claude-code, Opus 5.6. Plan ID: WEB-062. Shared product components changed; the demo has no copies.
- After a rejection or a request for changes, the title and the first card say so and what happens next: a change in the chat makes a new version to decide on. Checked on the demo service for both decisions.
- Before Send: the price summary names lines without a price and how long the price is valid; one sentence says what "assumed" means and one names the parts missing to go live; the list of what is not shown stands above the ticks. One tick names the number of assumed lines. `decide.ts`, the server, the three confirmations and what is sent are unchanged.
- Links to a part take the focus there, a refused send puts it on the reason, and a tab left open while the plan was decided elsewhere loads the new state. A second owner is no longer told that they approved the plan.
- The "Ask Seshna" bar on phones has the look of a secondary button on every page of the product. Its edge uses the stronger border token: the thin one falls to 2.7:1 over dark content in light mode.
- `POST /v1/discovery/try` also takes a discount and a purchase order. `try_plan.py` reads the approved plan's rules; unknown kinds and keys are refused, and an amount alone still means a sales order. The answer names the rule that decides.
- Why the general manager was named although the visitor said "I'm the owner": the scripted AI of that check returned no approver, so the plan kept its usual one ("Who approves large sales orders", assumed). With that fact the plan holds the owner. The answer now lists the usual settings it rests on.
- Checks: web tests, web script tests, studio tests, lint, types, docs and hygiene. Browser walk with scripted AI (approve, reject, try) in English and Arabic, 375x812 and 1280x800, light and dark: axe found nothing on five screens in each, no sideways scroll.
- Not checked: a native reader for the new Arabic lines, a screen reader, a real phone, the real host and AI.
