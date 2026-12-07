# Session log: bpl-047-sam-open-findings

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-047

## Summary
Closed the partner's findings still open on #476 (Tier 3): round-1 items 3 and 5 by wording only, and the three Lows of the 8579060b fix-check. Base branch merged first. No code changed.

## Files touched
- contracts/engine-adapter.md: section 12 and ADP-C-021 say the `frappe` alias belongs to the engine adapter only; the fake adapter and the conformance suite are canonical-only (round-1 item 3).
- docs/decisions/ADR-0086-backward-only-step-references-and-canonical-adapter-id.md: one drop condition, "when this ADR is Accepted", as in `engine.py` and the contract; acceptance waits for the 14 engine files that still send `frappe` and empties `LEGACY_ADAPTER_IDS` with a refusal test (round-1 item 5). ADR is Proposed, edited in place.
- docs/PLAN.md: stray space before the semicolon in BPL-070.
- docs/log/2026-12-07-eldon-claude-code-row-audit-fold-476.md (this PR's own unmerged log): RULES 53 labelled proposed (#581); Decisions and Tokens sections added.

- services/blueprint/tests/adapter/test_adp_canonical_adapter_id.py: new test fails if ADR-0086 is Accepted while `engine.py` still lists the `frappe` alias (item 5 asked for a check; advisor). ADR-0086 also keeps "no stored artifact or site state still holds `frappe`" in the acceptance condition (advisor).

## Decisions
- Item 3: keep the fake canonical-only and say so in the contract, instead of adding the engine's legacy id to `services/blueprint/adapter/fake.py`; the fake holds no state from before the rename.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of the new head; #469 merges first. Tests: services/blueprint/tests/adapter + contracts 335 passed (336 with the new test; the new test fails when the ADR status is set to Accepted); check_contracts OK.
