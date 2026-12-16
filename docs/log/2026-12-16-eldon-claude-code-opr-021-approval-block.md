# Session log: opr-021-approval-block

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-021

## Summary
The Tool API checker now recomputes the platform tools' approval block, every tool's limits and idempotency, and refuses a stored set whose other fields (the ones it cannot recompute without the Blueprint) do not have the generator's exact shape (ADR-0116 finding 2, next slice named in the 2026-12-10 artifact-v03 log).

## Files touched
- services/operate/toolapi/policy.py: `platform_approval(name)` and `tool_limits(name, key)`, the single source for the generator and the checker.
- services/operate/toolapi/gen_platform.py, generate.py: use them (output unchanged).
- services/operate/toolapi/shape.py (new): key sets and value shapes for tools, transitions, approval blocks, `requires`, `field_access`, `output_schema`, `requires_by_value`, labels, description, version, `toolApiVersion`.
- services/operate/toolapi/check.py: wires the shape checks; new codes TAPI-APPROVAL-003, TAPI-LIMITS-001, TAPI-SHAPE-003/004/005, TAPI-SCHEMA-002, TAPI-ROLE-003; idempotency recomputed for reads too.
- services/operate/tests/toolapi/test_platform_approval_shape.py (new, written first).

## Delegated tasks
- Advisor (Opus) before the approach: rate-limited, not available; went ahead on the ADR-0116 text.
- Security review (Sonnet agent, different model): 3 Medium findings, all fixed with tests: (1) Python `==` let `agent_required: 1` or `rate_per_minute: 120.0` pass, so platform approval and limits now compare as canonical JSON; (2) `scopes_by_role` values are now checked against the Blueprint scope shape; (3) entity approval blocks must agree with their rules (`required`, `conditional`, `self_approval`, `approver_roles`), `per_transition` must be true and guards must have the Blueprint guard shape. Not provable without the Blueprint and left to the signature: which scope a role has, which approver roles a rule names, and transition `allowed_roles` within the tool's roles.

## Decisions
- A mismatch is refused, never repaired: the stored block is not read as an input to the expected block.
- `requires_by_value` roles and transition `allowed_roles` must be a subset of the tool's roles (TAPI-ROLE-003).

## Tokens or cost
Unknown.

## Next step
OPR-021: contracts/tool-api.md (Checker paragraph) and ADR-0116 point 5 still say these fields rest on the signature alone; a contracts-lane edit must list the new codes.
