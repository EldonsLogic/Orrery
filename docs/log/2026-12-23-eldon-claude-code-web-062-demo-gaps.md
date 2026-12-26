# Session log: web-062-demo-gaps

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Opus-class
Plan IDs: WEB-062

## Summary
Closed gaps in the online judge demo (ADR-0140, still Proposed). Nothing is deployed and no PR is open.
- The sample company is Al Noor Trading in both languages.
- The approval screen shows the planned price; the placeholder price book's amounts no longer leave the host.
- The library's report components count as covered. Open parts are said in plain words; two always remain (applying approval rules, applying job roles), plus VAT and e-invoicing where a company is registered.
- "Try your plan": after approval, code says who must approve a sales order of a typed amount.
- An approval outlives a restart, for exactly the approved plan (by digest).
- Fact lines in the chat use the plan screen's short labels.

## Files touched
- services/studio: try_plan.py (new), online.py, apphost.py, review.py, decide.py, talk.py, _paths.py, apphost_labels.json, README.md, tests.
- web/app: messages, src/approval (TryPlan.tsx, tryOrder.ts), OwnerApprovalView.tsx.

## Checks
- services/studio and discovery interview: 495 passed and 1 outdated assertion, fixed; its file and the decision tests re-run, 62 passed. Web 1,669 passed; types and web lint ok.
- Browser, scripted AI: sample company button, Arabic approval and Try your plan at 375 px, English at 1280 px after a server restart. No sideways overflow.
- Real AI through the service, 12 conversations, 18 calls: 12 as expected, USD 0.30.
- Own security read of the diff: session cookie, origin and body limits cover the new route; a judge's approval opens nothing for another judge; amounts are parsed by a strict pattern.
- Not checked: the Arabic plan page at phone size, any real host.

## Decisions
- None new.

## Known limits
- The owner's decision is still sealed against the placeholder quote's digest, although the screen shows only the planned price.
- After a restart the approval is a stored digest, not the sealed log: it is evidence for the demo only.
- When the owner gives no currency, amounts show without one.
- The approval page still lists the identifiers of plan items (for example sales_order) in "What we will build".

## Tokens or cost
55,893 input and 3,843 output tokens, USD 0.30.

## Next step
WEB-062: security review of the service, container file, limit alert, then a PR when one of 896 to 899 is merged.

## Continued the same day: leftovers, security findings, gaps 6, 7 and 8
- "What we will build" uses plain names in both languages; a code without words is still listed by its id. Limits carry the company's currency, taken by code from the country when the owner names none.
- The approval is sealed against the plan and the planned price on the screen (`planned_price.json`), no placeholder amount. The mark that outlives a restart is keyed with a host secret and tied to the space, the plan and the price.
- Security review of 8521cfdec: H1, H2, M1 to M4 and L1 to L6 all confirmed and fixed. M4 was unverified in the review: 20 stalled requests stopped a real gunicorn for as long as they stayed open; with the fix the service answered again when the body limit ran out.
- One founder is told once a day per limit through a webhook (`notify.py`, tested with a fake only).
- Container file, pinned packages, licence rows, health and uptime notes (`services/studio/README.md`).
- Arabic at 375 px and English at 1280 and 375 px, sign-in to "Try your plan": no sideways overflow, no English left in Arabic except names, currency and document codes.

Checks: services/studio and services/discovery 1,772 passed, 5 expected failures; scripts 1,022; web 1,670; web lint and types ok; licence and hygiene checks ok.
Not checked: the container build itself (Docker is never started here; the same tree was assembled by hand, built and served on macOS), a real webhook, any real host, the real AI after these changes, a native reader for the new Arabic.
Known limits: stored answers from a database made before today cannot be read (new columns); nothing was online. If the host's address header is wrong, all visitors share one visitor's limits (40 spaces and USD 1 of AI a day), but nobody is locked out by wrong passcodes. The chat still brings back only the latest reply after a page change.
Next: check the address header on the real host, the partner's review of ADR-0140, then a PR.

## Continued: the second security review's findings (N1 to N7)
All seven were reproduced and fixed, one commit per group: 9447fccf3 (N1), c3d803d9f (N2), 9ccc3801b (N5, N7), d3d79c565 (N3, N4, N6).
- The review's fix for N1, `--keep-alive 0`, alone opened a new hole: 16 visitors who got their answer and stayed connected stopped the service for 32 seconds. `worker.py` limits headers, unread replies and hanging up, and a test runs the container's own command against 16 slow visitors. A proxy that receives whole requests first stays required (README, ADR-0140).
- A company named like the engine, typed while the AI is down, is no longer kept.
- Without a usable visitor address nobody signs in, and a founder is told. An address that uses up its share is reported too.

Checks: services/studio and services/discovery 1,806 passed, 5 expected failures; scripts 1,022; web app 1,670, web scripts 273, marketing 178; web lint and types, docs, licence and hygiene checks ok.
Not checked: Docker, Linux, a real host or proxy, a real webhook, the real AI after these changes. Without gunicorn installed, as in the studio job on CI, the slow-visitor test is skipped and only the command's settings are checked.
Known limits: three visitors at different addresses who have the passcode can still use up a day's AI budget; the interview then goes on without it. The chat still brings back only the latest reply after a page change.
Next: the checks on the real host listed in `services/studio/README.md`.

## Continued: the independent check of the N1 to N7 fixes (M1, M2 and the Lows)
The check found the code fixes hold. Its open points:
- M1, confirmed: the README's proxy check passed with no proxy. `services/studio/check_proxy.py` replaces it: three visitors slower than the container allows, then 160 open connections of each kind while `/healthz` must answer within 2 seconds. Against the container's own command without a proxy every step fails; behind a small test proxy that takes in whole requests and replies it passes. Both cases are tests.
- M2, confirmed by measuring again (macOS, localhost, no proxy, one burst): 160 unfinished headers 50 s, 64 slow bodies 60 s, 64 unread 20 MB replies 98 s. `worker.py`, the README and ADR-0140 item 8 now say so and require a proxy that buffers requests and replies, caps connections and is the only way in.
- An unread reply logs one line, `reply_not_read`; it was a full traceback (52 in the same measurement).
- A sign-in refused because of our own fault says so in Arabic and English.
- Judges who share one address can be refused together after 100 wrong passcodes: in the README with what to do before the event. The limit is unchanged.

Checks: services/studio and services/discovery 1,808 passed, 5 expected failures; web 1,670; web lint and types, docs and hygiene checks ok. In one parallel run two tests in `test_apphost_decide.py` failed with a connection reset; alone (three times) and in the full serial run they passed. That file was not changed.
Not checked: a real host or proxy, Linux, Docker; a native reader for the new Arabic line.
Left: CI does not install gunicorn, so the slow-visitor and proxy-check tests are skipped there. It needs `gunicorn==27.0.1` in the studio install step of `.github/workflows/tests.yml`.
