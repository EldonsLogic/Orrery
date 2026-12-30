# Session log: erp-008-adr-0039-writes

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent)
Plan IDs: ERP-008

## Summary
Fix round 4 of PR #1153 (ADR-0039 text only), on Eldon's side's review 6553339567: 1 Medium and 5 Low closed in the two texts, each time the stricter side, with one named allowance: three setup types (`Company`, `Item Group`, `Brand`) may be named on a write, because an ordinary order names them and they hold company-wide defaults, not business; nothing refuted. A fix-check of the prepared text (1 Medium, 6 Low) was answered in the same round. The place rule now holds for writing as for reading.

## Files touched
- docs/decisions/ADR-0039-role-and-permission-mapping.md: item 4 defines a place link once (Link or Dynamic Link to a location, on the record or its lines); writing follows the place rule on the stored record and on the record as it would be stored, refused on the server by an in-site place guard (not built), with what main does today; every record a write names passes the rule too, except a closed list of three setup types an ordinary order names (`Company`, `Item Group`, `Brand`; the link only), and a record of a withheld entity only once that entity is class 1; rename and merge refused to a scoped holder; class 1 needs the rule on every write and never counts the engine alone for writing (DENY-65); `item` for a scoped holder shows only its listed fields on the server, so a field added outside an apply is hidden at once (not built; `item` withheld until it is); Dynamic Links named in the baseline-grant bar and in the class 1 drift change; gate list, not-measured list and case count (56) updated; "on Eldon's general word" added in the #453 block; item 25 says exactly what is asked of Eldon.
- docs/architecture/role-and-permission-mapping.md: same rules pointed to ADR-0039; baseline-grant bar and RM-021 name Dynamic Links; scope row covers writing and Dynamic Links as withheld; level rule 6 says levels are the second check for `item`; new RM-024 and DENY-65 (writes against the place rule); DENY-35, 45, 58 and 62 aligned; an allowed write control.

## Decisions
- None new. No founder answer is added. ADR-0039 stays Proposed.

## Tokens or cost
Unknown.

## Next step
ERP-008: the coordinator posts the round; Eldon's side re-checks the same points; then Eldon's yes or no to ADR-0039 as a whole, the open points named in its section "Eldon's answers on his general word", and the drain corrections role (item 25).
