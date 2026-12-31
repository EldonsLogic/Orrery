# Session log: bpl-061-what-cannot-be-undone-goes-first

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W70 for coordinator coord-1231-0921)
Plan IDs: BPL-061

## Summary
The compiler no longer puts a change that cannot be undone beside a module step that can go back. It refuses the one plan and names each such change; `revision_between` gives the Blueprint revision in between, so the change is made in two plans.

## Files touched
- `services/blueprint/compiler/`: `split.py` is new; `core.py` asks it after a module change is compiled; `__init__.py` exports `revision_between`.
- `services/blueprint/tests/`: `compiler/test_cmp_split.py` and `adapter/test_adp_module_split.py` are new. Four older adapter tests compiled the mix that is refused now. Two (`test_adp_module_restored.py`, `test_adp_module_undo.py`) take the artifact from the reference builder, because an adapter still has to judge it; `test_adp_module_node.py` keeps only the change that cannot be undone; in `test_adp_module_first_try.py` crm stays as it was while marketing comes on.
- `services/studio/static/`: own words for a later change that cannot be undone (it gave the reason of a first build), and a sentence for each of the two new refusals, in English and Arabic.
- `contracts/engine-adapter.md` 9.5 and 18, ADR-0192 (Proposed), `services/blueprint/README.md`, the row BPL-061.
- The four Low findings of the read at da3c4b72: `services/blueprint/adapter/fake_run.py` and `fake_modules.py` with cases in `test_adp_module_restored.py` and `test_adp_module_first_try.py`; text in the contract (5.6.6, 5.9, 18) and in ADR-0192 point 7.

## Decisions
- Corrected settings after an undone switch-on: text and code differed. The code follows the text, which is the stricter one and the partner's condition.
- ADR-0192 decision 4 has the form and why. Two readings go further than what was agreed on #950: a switch-off and a changed setting are treated like a switch-on, and a module change that cannot be undone goes into the first plan.

## Findings
- crm is on, marketing comes on, and crm links to its campaign: the link cannot be undone and needs marketing, so it cannot go first. It has its own refusal (`CMP-ART-011`); the way is the rest first, then the link.
- A module that was off comes back in the same change as a longer field on its own entity: the adapter blocks the first plan before it runs, because no mapping entry says how the field is built. The module first, the field after it. As one plan this passed before. A test pins it.
- No caller can make such a change today: Studio edits neither fields nor modules, and the publisher compiles first builds only. The screen for two plans is not built.

## Tests
See the pull request. New cases were red before the code. Not checked: CI, a real bench, Docker. No second model has read this part.

## Tokens or cost
Unknown.

## Next step
BPL-061: one thing is left, team review of a plan without a module change (ADR-0187 open point 2). It waits for both founders.
