# Session log: erp-025-document-route-contract

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls)
Plan IDs: ERP-025

Cross-lane: approved by eldon (founder question 3 of ADR-0145: Eldon's side, 2026-12-24 20:13Z, comment on PR #924 https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854, "Your side writes the contract file, with Eldon's approval at the end", on Eldon's general word, on recommendation and not as read; the partner, 2026-12-27, comment on PR #950 https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228. It lets our side write the file; it does not approve its content, which waits on Eldon's approval at the end)

## Summary
Wrote the contract file ADR-0145 asks for (slice 7a's follow-up, documents only): `contracts/document-routes.md` 0.1.0 fixes the route, the body per kind, who may call, the HTTP status of every code, the error body, the gateway-to-engine request, the `X-Act-As` encoding, the engine's hand-back format and what fails closed, the audit fields, limits, the switch, the open items and the contract tests for 7b, 7c and 7e. No code. The route stays off.

## Files touched
- contracts/document-routes.md: new, version 0.1.0, draft.
- contracts/README.md: one index row for it.
- docs/log/2026-12-28-partner-claude-code-erp-025-document-route-contract.md: this log.

## Decisions
- No new ADR. Choices this file makes where ADR-0145 left the detail to it (each needs Eldon's approval of the file):
  - the error body is the gateway's own error form for every refusal on the route (one form; the gateway core already answers some refusals in it);
  - the engine hands back raw PDF bytes with two internal count headers, or a 200 JSON `{"code"}` refusal; a proof refusal stays the route guard's 404; anything else is `500 other`;
  - the version string in the `X-Act-As` encoding is length-prefixed like every field, and the header carries the signed bytes followed by the stamp;
  - a role store or `assignment-read` fault is `500 other` (ADR-0145 2.1: only token and membership failures keep the 403); the gateway's 30 s upstream limit is `503 document_render_limit`;
  - entity ids the role store lacks (payment entry, company, account) make every request refuse until the reviewed grant adds them;
  - the engine answers only a closed list of codes and maps every other code to `other` itself; the audit outcome is committed before the answer;
  - the key id and site name formats in the proof are proposed and 7b confirms them; the tenant id and `session_id` formats follow the gateway and identity code;
  - the shared web reader reads only a top-level `code`, so the document screen needs its own reader (Eldon's lane).
- Open, not picked here: how long the previous `S09` key id is accepted after a rotation (both founders; a card goes to both).

## Tokens or cost
Unknown.

## Next step
Eldon approves or changes `contracts/document-routes.md` (ADR-0145 founder question 3); then ERP-025 slices 7b and 7c start, with the `S09` window settled before 7b's key loading.
