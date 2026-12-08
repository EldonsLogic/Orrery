# Session log: bpl-074-blocks-production-item

Date: 2026-12-05
Author: eldon
Tool and model: claude / claude-opus-5-5
Plan IDs: BPL-074

## Summary
Go-live and a live re-issue blocked by an uncovered or not analysed gap item now refuse with the new code BS-018, raised explicitly in `machine.py` (no remap inside `BuildStateError`), and name the uncovered item ids; tests first. Second attempt with the wider scope the coordinator approved (first attempt stopped: scope too narrow).

## Files touched
- services/blueprint/build_state/machine.py: owner-approval answer must carry `uncoveredItems` (list of ids, unique, at most 200, empty unless `blocksProduction` is True); production refusal raises BS-018 with the ids, or BS-006 when nothing is named (gap report unreadable). Malformed answers stay BS-006.
- services/blueprint/build_state/errors.py: BS-018; `BuildStateError.items` carries the validated ids (the message stays fixed).
- services/blueprint/build_state/labels.json: `bs.error.BS-018` in English and Arabic with an `{item}` placeholder and the next step.
- services/blueprint/build_state/ports.py: port docstring names `uncoveredItems`.
- services/blueprint/tests/build_state/: BS-018 tests (code, ids, both-language label, fail-closed cases), fake returns `uncoveredItems`, code-range test widened to BS-018. BS-006 tests elsewhere unchanged.
- services/discovery/owner_approval/{flow.py,sections.py,README.md}, tests/owner_approval/test_oa_bpl071_kinds.py: the `verify` port returns `uncoveredItems` from the gap report.
- docs/PLAN.md: BPL-074 doing.

## Decisions
- The ids travel in `BuildStateError.items`, not in `detail` (which stays "never content") nor in the message. The label names one item via `{item}`; a screen renders one line per item (WEB-052), so the list separator is never built in code.
- Blocked with no item named stays BS-006 (fail closed: the evidence cannot be read). Ids that are not identifiers (`[A-Za-z0-9_.:-]{1,80}`), duplicates or over 200 are refused, never cut short.
- `uncoveredItems` is checked only on production calls (Opus advisor finding): earlier gates stay open even when the ids cannot be named. Known gap: gap ids can reach 200+ characters (analyse.py MAX_ID 200) but the machine names only ids of at most 80, so such an item gets BS-006 at go-live, not BS-018 (still refused). Follow-up if it matters: widen the id rule for this list.
- No contract or ADR change: contracts/build-states.md does not specify the port keys.

## Delegated tasks
- Opus advisor (read-only) reviewed the diff: no security defects; one fail-closed regression (item checks on non-production calls), fixed.

## Tokens or cost
Unknown.

## Next step
Tier 3: Opus review (production gate). WEB-052 shows the message (consider bidi isolation of `{item}` in Arabic there).

## Fix round: Fable review of #529 (fix-fable-a)
- Medium 1: an id the machine cannot name (outside `[A-Za-z0-9_.:-]{1,80}`, strings only) no longer turns the answer into BS-006 `owner_approval`. It is BS-018 with detail `blocks_production_partial` and the nameable ids in `items` (the others are never echoed). Wrong types, duplicates, more than 200, and the contradiction stay BS-006; the gate itself is unchanged (production still refuses). New tests: partial cases, wrong types, and a cross-service test that runs `owner_approval.sections.uncovered_items` over a report shaped as `analyse` builds it (long ref with non-ASCII) into the machine. This uses a hand-built report, not a full `analyse` run.
- Medium 2: WEB-052 row now says to map `kind` to `oa.gap.kind.*` and show the ref isolated, never the raw id in the sentence.
- Low: deploy order (ship both services together) added to the owner_approval README. Not done: item ids in the refusal audit entry (needs an audit-shape change in machine `_run`; left as a follow-up for Eldon to decide).
- Tests: build_state 228 passed, owner_approval 186 passed.
- CI fix: `evals/tests/test_e2e_rehearsal.py::test_uncovered_items_block_go_live_but_not_the_steps_before_it` still expected BS-006 for a blocked item; it now expects BS-018 with the `report:` ids (one assertion line, outside the PR's earlier files, same behaviour). 17 passed.
