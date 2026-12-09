# ADR-0111: Draft discard is R3 by default; R1 only with reviewed registry evidence

Status: Proposed
Owner: eldon
Approved by: pending. What exists: the partner's decision of 2026-12-06 on PR #467 (R3 is the standing policy; R1 for `cancel_draft` only an interim until OPR-028), recorded in the OPR-028 plan row, Q-107 and `docs/log/2026-12-06-eldon-claude-code-opr-021-partner-decision-fixes.md`. Still needed: the partner's review of the PR that holds this ADR and Eldon's recorded acceptance.

Plan ID: OPR-028 (Tier 3).

## Context
Q-107 (answered 2026-11-26): any transition on an entity that can post to the ledger or stock rates at least R3 until its cross-entity effects are modelled. PR #467 (OPR-021) kept one exception at R1 by Eldon's decision of 2026-12-04: discarding a record in the initial state into a cancel-named state (`cancel_draft`), on the reasoning that nothing in the initial state has posted. Nothing proves that for a given entity: a component may post on create or on save. On 2026-12-06 the partner decided R3 is the standing policy and R1 needs a reviewed evidence field. `contracts/tool-api.md` (Transitions, Registry) still states `cancel_draft` is R1 and that the registry never lowers anything.

## Decision
1. **R3 default.** A draft discard that can post (effective ledger flag true: class stock or ledger, or registry `entity_effects.<id>.ledger` true) is R3. The stock and ledger rows of the risk table carry R3 for `cancel_draft`, so raw-table readers also fail closed. A draft discard on a plain entity with no ledger effect stays R1: nothing can post.
2. **Evidence field.** The L0 registry may carry `draft_discard_evidence: {entity_id: {"posts_nothing": true, "basis": "<reviewed reference>"}}`. With it, a pure draft discard of that entity is R1. "Reviewed" rests on the registry itself (L0 configuration with a named source, its hash recorded in the set, the same trust as `entity_classes`); `basis` is format-checked only and names where the review is recorded.
3. **Narrow scope.** Evidence never lowers a discard whose id or target state carries a posting or reversal word (that is rated as a reversal), never touches any other transition kind, and never changes an entity class or effect. It covers every initial-to-cancel-named move of that entity.
4. **Fail closed.** A malformed entry (not a mapping, empty id, missing or extra keys, `posts_nothing` not the literal true, basis not a reference) is `TAPI-REGISTRY-001` and refuses the whole set. The checker recomputes with the same registry; a set built with evidence and checked without it is `TAPI-REGISTRY-003`, a stored R1 without evidence is `TAPI-RISK-003`.
5. **Contract.** Tool API 0.3.3 to 0.3.4, a patch: no tool, request, response or error shape changes (the new field is in the internal L0 registry, the error codes already exist), and the default only narrows. `contracts/tool-api.md` Transitions now says R3 when the entity can post and R1 with registry evidence; Registry names the one lowering input and its refusal; `contracts/README.md` lists 0.3.4; `contracts/tests/test_tool_api_draft_discard.py` holds the wording. `toolApiVersion` (the stored set format, 0.2.0) is unchanged. Open PR #468 (PLT-036) moves the Tool API to 0.4.0; whichever merges second carries both changes under its number.

## Alternatives rejected
- **Keep R1 (decision of 2026-12-04):** rests on an unproven assumption that a draft posts nothing; the partner rejected it.
- **Evidence from a component manifest:** manifests only raise (ADR-0037); a hostile or wrong component could make a posting discard agent-cheap.
- **A built-in reviewed table of discard-safe entities:** would need per-engine proof for every listed entity now; the registry entry carries its own basis and is recorded in the set hash.
- **R3 also for plain entities without a ledger effect:** approval friction with no posting risk to cover.

## Consequences
- Easier: the floor has no unproven exception; evidence is explicit, per entity and traceable.
- Harder: until a registry carries evidence, every posting-class draft discard needs approval for agents (it already did, because the effects demand `agent_required`); humans see R3 on a draft discard.
- Owed: the stale Q-107 interim note in `docs/open-questions.md`; who reviews a `basis` entry before a real registry carries one.

## Supersedes
none (replaces the interim R1 of PR #467, which was never an ADR).
