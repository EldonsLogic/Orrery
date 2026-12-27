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
- The compiler refuses every plan with an assistant (`CMP-ART-001 /assistants`), which no row said. A test pins it; the rule is item 4 on the row. The tests of assistants against the tool set use a stand-in compile.

## Round 1 of the security review (head `f67a440c1`, by Claude Sonnet 5.6: 2 Medium, 3 Low), all closed
- One live plan per company: a go-live is refused with BS-023 while another plan is live or its go-live is pending or in recovery, before a set is made and again inside the write. The sealed log now works one write at a time per company, so of two go-lives at the same moment one wins.
- Every check runs once more inside the write that starts the apply, and before an apply is sent again; an apply that somebody else settled meanwhile is not sent again.
- The lease of an apply starts after publishing.
- The stored artifact passes its own check, and the pin covers the registry and the manifests (`inputsHash`).
- The row names the host wiring (5) and the missing way to sign the set of a live company again, with a recommendation (6).
- Red first: 41 of 42 new machine tests and 8 store cases failed on the old code; the one that passed pins the normal path (a new revision after a roll-back goes live). Then 355, 89, 232 (owner approval) and 24 (rehearsal) passed.
- 22 guards of this round taken out in a copy: 21 turned a test red; the last one, the comparison of the artifact with the pin, got its own case (an artifact changed and sealed again), which now turns red.
- The artifact's own check on every load costs time: one `Releases.live` call takes about 103 ms on the trading fixture, about 31 ms before.
- No company can be in the state with two live plans: no host builds or goes live yet, and the log lives in memory.

## After the re-check (head `da8d4ca6b`, by Claude Sonnet 5.6: pass)
- Each load compares the artifact's id and its whole `integrity` block with the pin; the full check runs where the set is made. `Releases.live` takes about 24 ms on the trading fixture (median of 30), and a stricter artifact contract no longer shuts a live company out.
- 18 kinds of edit that the full check refuses are refused at each load too, and so is a well-formed signature that nothing verifies yet. The comparison weakened in 8 ways in a copy: a test turned red each time. 106 store tests passed.
- Row item 5 says what every build needs and what only a plan with such an assistant needs.

## Partner's review of 2026-12-26 (head `f3019c5c1`: 1 Medium, 6 Low, 1 test gap), all closed
- M1: the publisher compiles the plan itself. `kind` sets the environment (live means production); the host gives only the component registry, the engine mapping and the adapter's capabilities. Before, a sandbox artifact went live, in the shape of 0.1.0 and of 0.3.0. What goes live names each manifest by digest; a sandbox artifact of 0.1.0 or 0.2.0 may still go without, because a sandbox holds no real data and the go-live compiles again.
- L1: the machine compares `blueprintHash` with the content it has just checked before it seals a release (BS-021).
- L2, L6: `ports.py`, `sealed.py` and `releases.py` say what a real host must bring: a time limit on the ports asked inside the log write, a kept live pin, the second compile in the engine adapter, and the removal of old rows. Row item 5 names them.
- L3: a missing component registry or engine target refuses now, at publish and before an apply is sent again; without a registry the second check passed before. Metrics and connectors (BP-REF-002) stay a warning, because the metric registry knows 4 metrics, today's templates use others, and there is no connector registry. The text says so.
- L4: the sentence of BS-023 sends the person to the team for the next step, in English and Arabic.
- L5: row item 7 names the two things a go-live does not check.
- T1: a case with one instruction catalogue per company, for publish and for the second check.
- Red first on the old code: a sandbox build that goes live (both shapes), a release of another plan that gets sealed, and the second check without a registry. 17 guards taken out in a copy, one at a time: every one turned a test red.
- Passed: `tests/toolapi` 1765, `build_state` with the compiler 928, owner approval 232, rehearsal 24, contracts 1362, studio 1526.

## Decisions
- The host hands over inputs instead of a compile callback, so there is no answer of the host left to check for its environment. The mapping leaves no trace in an artifact, so a check of a finished one could not prove a production compile.
- A second live plan has its own sentence (BS-023) in place of the general BS-005, so a person reads what is in the way.
- Started from main, not stacked on #1011: nothing here depends on the new tool set format, and the only file shared with #1011 and #1037 is `docs/PLAN.md`, on another row.
- The live revision and set digest come from the machine's sealed log, so whoever writes the store of tool sets cannot say which set is live.
- The Arabic sentences are not read by a native speaker yet.

## Next step
OPR-021 stays open for the seven items on its row; the first and the third wait for #1011, the fourth and part of the fifth need the partner's adapter, the sixth comes before the first go-live.
