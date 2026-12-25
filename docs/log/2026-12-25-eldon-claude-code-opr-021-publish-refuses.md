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
- `services/blueprint/tests/build_state` 309 passed; `test_publish.py` and `test_signed_set.py` 82 passed; `evals/tests/test_e2e_rehearsal.py` 24 passed; the full suites on GitHub are green at `c9ca23c1a`.
- 53 guards taken out in a copy, one at a time: every one turned a test red.
- The first push failed on GitHub: mistakes in the new tests, one missing exemption for a method that only reads, and the compiler finding below.
- One `Releases.live` call takes about 31 ms on the trading fixture.
- The compiler refuses every plan with an assistant (`CMP-ART-001 /assistants`), which no row said. A test pins it; the rule is item 4 on the row. The tests of assistants against the tool set use a stand-in compile.

## Decisions
- Started from main, not stacked on #1011: nothing here depends on the new tool set format, and the only file shared with #1011 and #1037 is `docs/PLAN.md`, on another row.
- The live revision and set digest come from the machine's sealed log, so whoever writes the store of tool sets cannot say which set is live.
- The Arabic sentences are not read by a native speaker yet.

## Next step
OPR-021 stays open for the four items on its row; the first and the third wait for #1011, the fourth needs the partner's adapter.
