# Session log: opr-021-publish-refuses

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-021

## Summary
A plan's tool set is made, checked, signed and stored before the sandbox build and before the go-live. A plan that breaks BP-AST-014 or 015 is refused there, and the stored set is checked again before every use.

## Files touched
- `services/operate/toolapi/publish.py`, `releases.py`: the publisher, the store and the only way back out of it.
- `services/blueprint/build_state/`: the `tool_sets` port, `release.py`, the sealed release in `apply_started`, `live_release`, BS-019 to BS-022 in English and Arabic; the engine port gets the hash of the checked artifact.
- `contracts/build-states.md`, ADR-0116 items 6 to 9, ADR-0050 item 12 (both Proposed), the plan row.
- Tests: `test_publish.py`, `test_bs_tool_sets.py`; the rehearsal in `evals` runs with the real publisher.

## Results
- The compiler refuses every plan with an assistant (`CMP-ART-001 /assistants`), which no row said. A test pins it; the rule is item 4 on the row. The tests of assistants against the tool set use a stand-in compile.

## Decisions
- Started from main, not stacked on #1011: nothing here depends on the new tool set format, and no file of #1011 or #1037 is changed except their own rows' neighbour in `docs/PLAN.md`.
- The live revision and set digest come from the machine's sealed log, so whoever writes the store of tool sets cannot say which set is live.
- The Arabic sentences are not read by a native speaker yet.

## Next step
OPR-021 stays open for the four items on its row; the first and the third wait for #1011, the fourth needs the partner's adapter.
