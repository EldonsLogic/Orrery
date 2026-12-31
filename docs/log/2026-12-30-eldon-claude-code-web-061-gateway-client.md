# Session log: web-061-gateway-client

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W26, sub-agent of the coordinator)
Plan IDs: WEB-061

## Summary
PR A of WEB-061: the public pages can call the gateway adapter through a signed client, and the wire rules are written down for the gateway side. The row stays open; production still answers 503.

## Go-ahead for the whole piece
The partner said yes on 2026-12-30 19:02Z (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221): "Two pieces your side builds in our part of the code: "A": the link between the public web pages and our gateway (we review it as Tier 3) ... New files only, plus one step in the checks". PR A touches no file of the partner's lane; PR B and C will, under that answer.

## Files touched
- `web/public/src/gateway-port.mjs`: new client (`createGatewayPort`), the signature, and the switch by environment (`gatewayPortFromEnv`).
- `web/public/src/gateway-port.test.mjs`, `gateway-port.vectors.json`: tests against a local gateway stand-in; signature vectors computed in Python.
- `web/public/src/tokens.mjs`, `handler.mjs`: `verifyToken` returns the key id (`kid`) and the page passes it to `accept` (ADR-0119). Shared format rules and `readLimited` are exported, not copied.
- `web/public/src/sharedstore.mjs`: `linkSecrets` exported, so a gateway secret that is also a link key is refused.
- `web/public/api/index.mjs`, `src/preview.test.mjs`: the gateway port when all three variables are set; the preview adapter and its gate are unchanged.
- `web/public/README.md`: "Gateway wire rules (WEB-061)".
- `docs/decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md`, `INDEX.md`, `docs/open-questions.md` (Q-844): fix round 1.
- `docs/PLAN.md`: WEB-061 `todo` to `doing` (the task-trail check asks for it).

## Decisions
- First round: no ADR (corrected in fix round 1: ADR-0189). Within the plan's design the wire rules add two things: an answer repeats the request id, so it cannot be taken for the answer to another call; and the gateway refuses a request id it has already seen.
- A deploy that names the preview adapter never gets the gateway port, so a refused opt-in stays a 503.

## Fix round 1
Two reads of head ff1a22c9 (Claude Sonnet 5.6 for Eldon; Claude Sonnet 5.5 for the partner, review of 2026-12-30 20:11Z), the same two Mediums in both. Author of the fixes: Claude Opus 5.6.
- Medium 1, no decision record: [ADR-0189](../decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md), Proposed. It claims no founder's answer and leaves one question open: whether the gateway may take the page's word for the link.
- Medium 2, silent faults: every fault logs one line with a reason code, the operation and the request id; an unknown unsubscribe and a refused payment address have their own event. Tests hold the whole line to a fixed form.
- Lows fixed: repeated fields and bytes that are not UTF-8 are refused; a title with control or direction-turning characters is refused; the key id is part of the signed text (new vectors); a bare IP address or localhost is refused as the gateway address; link keys that cannot be read mean no port; the receiver's rules are complete in the README (formats, order of checks, 180 seconds, unsigned answers, the alert for an unknown unsubscribe); tests for the default time limit, its upper bound, the dropped body and a really closed port.
- Left: the key runbook (PR C has it; the README and the ADR hold the steps until then). A preview opt-in next to gateway variables writes no event of its own; a refused opt-in already logs one.
- Q-844: Eldon's answer by button, option (a), is in the row. No open PR edits it.
- Checked: 152 tests pass; 23 guards taken out one by one, each turned a test red; the unchanged conformance suite passes 14 of 14 through this client against a throwaway stand-in, which says nothing about the real gateway.

## Fix round 2 (2026-12-30, writer W29, Claude Opus 5.6)
Both second reads of c93cd6e9 passed the page's half with Lows.
- Fixed: a title with U+2066 to U+2069 is refused; the replacement character U+FFFD is refused in every form, also as a JSON escape, and the README names it; the README tells the issuer to make refs of at least 22 random characters and gives the unit of the lengths in the table.
- Left: the key runbook (last PR of WEB-061).
- ADR-0189 now holds Eldon's answer by button of 2026-12-30, "Server checks its own list (Recommended)" (#950 comment 8235478461): choice (b). The partner's answer is owed and the record stays Proposed. The README's rules for the gateway say what is checked. The check itself is in PR #1202.
- The Q-844 row now says "once per document version, whichever link it came by", as Eldon was told.
- Checked: 152 tests pass; the three new checks taken out one by one, each turned a test red.

## Tokens or cost
Unknown.

## Next step
WEB-061 PR B (store, tenants, replay, audit in `services/gateway/public_links/`), then PR C (request handler, conformance run, row to `done`).
