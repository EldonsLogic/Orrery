# Session log: web-035-omnichannel-inbox

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-035

## Summary
Built the WEB-035 inbox screen on fixtures from the DSC-022 contract: conversation list and thread for WhatsApp, Facebook Messenger and SMS, in Arabic and English, read only. No subagents; one advisor check on the plan.

## Files touched
- web/app/src/components/inbox/: fixture, views, host screen, CSS, tests
- web/app/src/app/(app)/inbox/: list and thread routes
- web/app/src/components/shell/SideNav.tsx, RouteTitle.tsx, web/app/messages/en.json, ar.json: sidebar link, page title, strings
- docs/PLAN.md: WEB-035 todo to doing

## Decisions
- No new ADR. Instagram has no threads: contract 0.1.0 carries no Instagram inbound or send (Q-724); the screen says it is not available yet.
- The contract defines no inbox roles and no Blueprint module, so only `owner` may open it (assumption to confirm).
- No reply, send or confirm control. Customer text is plain text, never a link.
- Branch is stacked on the #703 branch, which sets the row to todo.
- Not checked: native-speaker review of the Arabic copy (RULES 32). Locally `node --test scripts/` fails to load on Node 22 (CI uses Node 20); the same files pass when listed.

## Tokens or cost
Unknown.

## Next step
Different-model review of the WEB-035 PR (Tier 2), merge after #703, then flip WEB-035 to done.
