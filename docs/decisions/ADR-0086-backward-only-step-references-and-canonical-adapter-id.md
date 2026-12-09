# ADR-0086: Backward-only step references, and `change_engine` as the canonical adapter id

Status: Proposed
Owner: eldon
Approved by: pending (partner to accept; answers Q-54 and Q-53 were given by Eldon on 2026-11-26 and the sample re-seal was approved by Eldon on 2026-12-03)

## Context
The compiler (BPL-004) turns a Blueprint into an ordered list of steps. Phase order does not cover references between steps: an entity names its workflow and a workflow names its approvals, so the plan view can show forward references (Q-54). Separately, the sample artifacts, the example Blueprint and the fakes used the engine's own name as the adapter id while the fixture and mapping said `change_engine` (Q-53, Q-77). The engine is invisible to customers (ADR-0016), so its own name must not appear in an artifact. Answers are in [open-questions.md](../open-questions.md) (Q-53, Q-54, Q-77). BPL-047 carries the work.

## Decision
1. Backward-only references. The compiler orders steps so every reference points to an earlier step. A cycle is split into a create step and a later link step. The adapter gets no new duty to resolve forward references; it keeps refusing, fail closed, any step whose reference does not exist at apply time.
2. `change_engine` is the canonical adapter id. The real adapter reports it as its `adapterId`; the fakes, the example Blueprint and the three compiled-artifact samples use it. The samples' `contentHash` and `artifactId` values were regenerated with the repo's own sealing helper (`seal` in `services/blueprint/adapter/testkit.py`), not edited by hand.
3. Legacy alias. The engine adapter keeps accepting `frappe` as an `engineTarget.adapter` value (`LEGACY_ADAPTER_IDS` in `apps/engine/change_engine/change_engine/adapter/engine.py`) so older artifacts and stored state still load. It always reports `change_engine`. Only the engine adapter has the alias: the fake adapter and the conformance suite are canonical-only, since they hold no state stored before the rename. The alias is dropped when this ADR is Accepted, the same condition `engine.py` and the contract (section 16, item 12) state. Acceptance therefore waits until the engine tests and `proofs/phase0_bench_proof.py` that still send `frappe` (14 files at this head) use `change_engine` and no stored artifact or site state still holds `frappe`, and the accepting change empties `LEGACY_ADAPTER_IDS` with a test that `frappe` is refused. Reads only normalise a legacy site in memory (`_canonical_site` in `engine.py`), so the stored-state condition must be shown, not assumed: the accepting change either includes a one-off rewrite of stored `frappe` site rows and stored artifacts to `change_engine`, or records in its session log a check of the site and artifact stores that finds none. Until then a test (`test_legacy_alias_goes_when_adr_0086_is_accepted`) fails if this ADR is Accepted while the alias is still listed.

## Alternatives rejected
- Adapter resolves forward references: adds a resolution duty and a way for a step to succeed or fail depending on later steps; harder to keep deterministic and to audit.
- Reorder phases to avoid all references: cannot remove cycles such as entity and workflow.
- Keep the engine's own name as the adapter id: puts the engine's name into customer-visible artifacts (ADR-0016) and keeps two ids in Studio (Q-77).

## Consequences
- The compiler (BPL-004) must emit backward-only order with create-then-link for cycles; the contract text for rule 1 is added when that lands (not in this change).
- Sealed sample hashes change, so anything pinning the old sample hashes must be re-pinned; none found in the repo.
- Studio can show one artifact id once the real adapter reports `change_engine` (Q-77).

## Supersedes
none
