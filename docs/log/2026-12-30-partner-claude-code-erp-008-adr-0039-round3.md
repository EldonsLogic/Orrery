# Session log: erp-008-adr-0039-round3

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent)
Plan IDs: ERP-008

## Summary
Fix round 3 of PR #1153 (ADR-0039 text only), on the partner's answer to card 40 on #950 (one more round, only the points of Eldon's side's review 6552326712, the stricter side each time): 1 High, 4 Medium and 8 Low closed in the two texts; nothing refuted.

## Files touched
- docs/decisions/ADR-0039-role-and-permission-mapping.md: the place rule stated once in item 4 (every place link of any kind on a record and its lines inside the limit, ADR-0153 item 5); class 1 needs that rule enforced on every read route, and a Dynamic Link that can name a place keeps a type withheld; `item` shows only ADR-0153 item 11's list, every other field the site has hidden (levels and fingerprint included), and waits for DENY-39 and so for a class 1 type; Eldon's answers on his general word of 2026-12-28 recorded as quotes in a new section (interim rule, item 20), with what stays open by name; export withheld on masked and scoped entities, and what main does wider today (item 24); built-in roles only lose access (item 1, item 15); disable of an agent's engine user reported done only after the engine's read (items 10, 22); stale and not-built statements corrected (#1152 merged, contract section 13, `assigned_records` at the gateway, `scope_conflict`, the fence, the visible reason); DENY-39 allowed control; denied cases now 55.
- docs/architecture/role-and-permission-mapping.md: same rules pointed to ADR-0039; RM-004, RM-013, RM-018, RM-019, RM-021 and the export row aligned; DENY-16, 35, 39, 42, 45, 58 aligned; new DENY-60 (mixed places), DENY-61 (empty places and scope), DENY-62 (`item` for a one-warehouse holder), DENY-63 (filter, sort, group-by on hidden fields), DENY-64 (export on masked and scoped entities); allowed controls; D-1 to D-5 wording.

## Decisions
- None new. Founder answers are only quoted (comments 8163283819, 8199159173, 8201257112, 8202925967 on #950). ADR-0039 stays Proposed.

## Tokens or cost
Unknown.

## Next step
ERP-008: the coordinator posts the round; Eldon's side re-checks the same points; then Eldon's yes or no to ADR-0039 as a whole, the open points named in its section "Eldon's answers on his general word", and the drain corrections role (item 25).
