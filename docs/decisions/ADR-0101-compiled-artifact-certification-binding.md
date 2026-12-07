# ADR-0101: Compiled artifacts carry component certification levels; the adapter re-checks them

Status: Proposed
Owner: eldon
Approved by: pending (Q-297 resolved by the partner 2026-12-07, "Confirm"; row BPL-086 proposed on #571; same-model advisor review recorded in the BPL-086 session log; the cross-model security review RULES 42 asks for is the partner's Tier 3 review or Codex, pending)

## Context
ADR-0034 makes component eligibility a compile and publish gate: the compiler refuses a component whose certification level the registry does not allow for the environment (`services/blueprint/compiler/components.py`). The engine adapter receives only the compiled artifact, which named each component's id and version but not its level, so it could not re-check eligibility. Q-297 asked whether eligibility stays a compile gate or the artifact must carry levels; the partner confirmed the proposed answer: keep the compile gate and add defence in depth, with the artifact carrying each component's level and manifest digest and the adapter refusing a component below the required level (fail closed). ADR-0034 also requires that an owner never reviews their own component; the CI check (GOV-055) covers files in the repo, but registry admission did not apply the rule.

## Decision
1. Compiled-artifact schema 0.3.0 and engine-adapter contract 0.3.0. Every `components[]` entry carries `certificationLevel` (the manifest's level enum) and `manifestDigest` (`sha256:` over the canonical JSON of the manifest exactly as admitted, the same canonical rule as `integrity.algorithm`). Both are required in 0.3.0 and absent in 0.1.0 and 0.2.0, so "unbound" can never be confused with "fields stripped". 0.3.0 may carry derived reorders (a superset of 0.2.0). The compiler binds forward and inverse artifacts alike; the inverse carries the base revision's resolved components. It takes the target adapter's `artifactSchemaVersions` (`compile_blueprint(..., artifact_schemas=...)`, like `adapter_features` for ADR-0075): a production artifact is always bound, and a production compile for an adapter that states a list without 0.3.0 is refused (`CMP-ART-008`, fail closed); a sandbox artifact is bound when the adapter lists 0.3.0 and keeps the pre-binding shape otherwise, including when no list is given. That keeps the partner's real adapter, which speaks only 0.1 until ERP-046, and its offline tests that compile with our compiler in sandbox, working unchanged.
2. Level and digest come from the one registry manifest the compiler resolved for that id and version, never from the Blueprint or a caller. The digest helper (`registry.manifest_digest`) and the environment table (`registry.ELIGIBLE_LEVELS`) each have one definition.
3. The adapter checks eligibility (contract 4.4) on `plan`, `preview`, `apply` and `rollback`, after the integrity and target checks, for the artifact and its embedded inverse: `sandbox` allows `tested` and above, `production` allows `certified` and `regulated`, `draft` is allowed nowhere, an unknown site class allows nothing, for pre-binding artifacts too. A refusal is the new error `component_not_eligible` (not retryable, no effect, no event), whose details carry only a pointer.
4. Pre-binding artifacts (0.1.0, 0.2.0) carry no levels. On a production site the contract says SHOULD refuse in 0.3.0 and the real adapter MUST from ERP-046 (ADP-C-075). The fake implements it behind `require_binding` because the existing suite applies 0.1.0 samples to production sites.
5. Version pairing (contract 4.3) extends to 0.3: contract 0.3.x goes only with artifact schema 0.3.0 (ADP-C-074).
6. Registry admission refuses a manifest whose `owner.github` appears in `certification.reviewedBy` (case-insensitive, any level), new code `REG-011`.
7. The three 0.1.0 sample artifacts stay byte-identical: the partner's real adapter speaks only 0.1 and its bench tests load them. 0.3.0 samples are added beside them: they are not compiler output but the 0.1.0 samples with `artifactSchema` 0.3.0 and each component bound to the fixture registry manifest of the same id and version, resealed (`bind()` in `services/blueprint/tests/adapter/test_adp_binding.py`, which pins that derivation). ERP-046 retires or regenerates the 0.1.0 samples when the real adapter moves to 0.3.

## Security
- The content hash is self-computed and `integrity.signature` is null, so the hash is not authentication. Whoever can alter an artifact in transit or at rest can raise a level and recompute the hash; the adapter check stops a mistaken, stale or downgraded-by-accident artifact, not a forged one. It closes when artifact signing (engine-adapter 16.8) or a check of `manifestDigest` against a trusted registry lands; ERP-046 records the limit and opens that follow-up if signing has not landed.
- `component_not_eligible` details name the failing entry only, never the level or digest (no oracle).
- Unique, sorted component ids are a validator rule, not a schema rule: the fake refuses duplicates or a wrong order with `invalid_request` before the level check, so an entry cannot shadow another; the real adapter must too (ERP-046).
- Until ERP-046 an unbound artifact (a sandbox compile without `artifact_schemas`, or any 0.1.0 or 0.2.0 artifact sent at contract 0.1 or 0.2) is not refused on a production site by default: that is a downgrade path around the level gate, needing no forgery. ERP-046 (production refuses pre-binding artifacts, ADP-C-075 as MUST) is therefore a go-live precondition for any production site. It is recorded where it blocks: the ERP-046 plan row ("done before any production site goes live") and risk R-036 in `docs/risks.md`.
- The check covers listed components only; steps are not yet tied to the components they need.
- Registry admission requires the exact login charset before REG-011 compares (the schema pattern accepts a trailing newline under `re.search`).
- Eligibility stays enforced first at compile and publish; the adapter check is a second, independent gate.

## Alternatives rejected
- Optional level fields in 0.2.x: an adapter could not tell an unbound artifact from one whose fields were stripped, so the check would be advisory.
- Regenerating the three shared samples in place: breaks the partner's real adapter bench tests (0.1 only) in their lane until ERP-046.
- Always emitting 0.3.0: breaks the partner's offline CI tests that compile in sandbox and feed the real adapter (0.1 only), in their lane, until ERP-046 (found by the pre-done review).
- Refusing pre-binding artifacts on production in the fake by default now: invalidates most of the conformance suite, which uses 0.1.0 samples on production sites; the contract states the rule and ERP-046 enforces it.
- Fetching levels from the registry at apply time instead of carrying them: the adapter has no registry and must not trust a network call more than the artifact; the digest leaves room for that check later.

## Consequences
- A bound artifact differs from the pre-binding one only in `artifactSchema` and `components` (hence `contentHash` and `artifactId`); steps do not. Sandbox compiles without a 0.3.0 adapter are byte-identical to before.
- ERP-046 (partner, G2): the real adapter lists contract and artifact schema 0.3, applies 4.4, refuses pre-binding artifacts on production, moves the 0.1.0 samples, and its callers pass `artifact_schemas`; after that the sandbox default can flip to bound.
- Signing or a trusted-registry digest check is the follow-up that makes the level binding hold against forgery.

## Supersedes
none (extends ADR-0034, ADR-0072)
