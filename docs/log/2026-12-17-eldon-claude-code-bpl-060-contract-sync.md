# Session log: bpl-060-contract-sync

Date: 2026-12-17
Author: eldon
Tool and model: claude-code, Claude Opus 5.5 (one worker, no subagents)
Plan IDs: BPL-060

## Summary
The Blueprint contract now names the validator codes that enforce the module cross-rules (BP-MOD-011 to BP-MOD-022, merged in #683) instead of "contract text until BPL-060", and states that a presence test on a plain field id must resolve (the contract still said it was not checked). Blueprint 0.15.0, because #683 tightened the validator. No validator code changed.

## Files touched
- contracts/blueprint.schema.json: version 0.15.0; module entries of x-validator-rules name their codes.
- contracts/blueprint-modules.md: version 0.15.0, owed-check sentences replaced by their codes, changelog entry.
- contracts/tests/test_blueprint_modules.py: each module entry must name its codes; no "contract text until BPL-060" left (failing first).
- contracts/README.md, services/blueprint/README.md: version and wording.
- docs/decisions/ADR-0079-engine-core-modules-in-the-blueprint.md (Proposed): note for the 0.15.0 tightening, as for 0.12.0 and 0.14.0.

## Decisions
- None new. The version bump follows contracts/README.md rule 1 and the ADR-0079 note precedent.

## Tokens or cost
Unknown.

## Next step
BPL-060 stays `doing`. Left, all outside a validator slice in Eldon's lane: segment member counts within the viewer's row scope and hiding counts and approval from roles outside `visibleToRoles` (no marketing component or send path exists yet; the component is BPL-059, partner's lane); the href placeholder check needs the closed non-identifier placeholder list, which the contract gives to the marketing component (BPL-059); the renderer's contrast refusal needs the renderer; server-side stamping of `modules.manufacturing.provenance` (BP-MOD-018 relies on it) has no owner location yet.

## Review follow-up (Sonnet 5.5 review of #797, Lows 1 to 4)
- Schema wording only, no behaviour or version change: the renderer's contrast refusal is owed (UNVERIFIED), the campaign rule names `modules.marketing.entities.campaign` (what BP-MOD-019 compares), the manufacturing rules say the validator emits an error (BP-MOD-017, BP-MOD-018).
- `docs/PLAN.md` BPL-060 row no longer calls the "contract text until BPL-060" marking the work. ADR-0079 did not repeat the wording.
- Checks: schema parses as JSON; `pytest` is not installed here so the contract tests were not run.
