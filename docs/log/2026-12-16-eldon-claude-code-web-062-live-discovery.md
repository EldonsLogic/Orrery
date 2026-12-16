# Session log: web-062-live-discovery

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: WEB-062

## Summary
New plan row WEB-062 (Eldon approved adding it on 2026-12-16, over the plan row cap) and its first slice: the chat interview and the Blueprint draft screen run against the real Discovery code through a loopback demo host, behind a flag that is off by default.

## Files touched
- docs/PLAN.md: row WEB-062 with its remaining work
- services/studio/apphost.py, apphost_labels.json, tests/test_apphost.py, README.md: loopback demo host (agent stream and draft)
- web/app/src/lib/live.ts, components/blueprint/LiveBlueprint.tsx, ChatView.tsx, BlueprintView.tsx: flag and live screens
- web/app/src/blueprint/summary.ts: tolerates a draft whose locale is left to the country pack
- web/app/messages/{en,ar}.json, web/app/README.md, web/app/src/lib/live.test.tsx

## Checks
- studio tests pass (every reply checked non-empty in both languages; a non-owner is refused); web vitest and lint and typecheck pass
- Clicked through in the local browser: greeting and first question in the chat, rest of the interview driven by script, Blueprint draft rendered (Arabic, dark)
- Security self-check: loopback bind only, Host and Origin checked, bearer token compared in constant time, fail closed, owner role required, web sends the token only to a loopback origin
- A review by a different model is still owed

## Decisions
- The demo host is a developer tool beside the Studio, not a gateway or product route. A product route for the draft needs an ADR and a security review.

## Tokens or cost
Unknown.

## Next step
WEB-062 remaining work (in the plan row). Seen while testing, not fixed here: `console.audit.actions` message keys contain dots and log an IntlError on every page in dev.
