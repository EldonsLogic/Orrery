"""Injected ports. build_state imports nothing from services/control-plane or the engine (Q-432): the host wires
thin adapters. All are duck-typed; the machine validates every answer strictly and treats anything unexpected as a
refusal.

Identity: `resolve(claims, *, step_up: bool) -> Principal`. Claim assumptions (ADR-0047, ADR-0048; the host adapter
over the identity service must guarantee them, the machine cannot):
- `claims` are the verified, live claims of the calling session (token live, session version current), never a value
  from a request body.
- `kind` is "human" only for an interactive human session. Agent tokens (ADR-0048) and service accounts are "agent"
  and "service"; they can never pass a gate.
- When `step_up` is true the adapter consumes one fresh MFA step-up (ADR-0047; one decision per step-up) and raises
  if there is none; it sets `Principal.step_up` True only then. The machine requires both.
- When `step_up` is false the adapter spends nothing and records nothing, also when it refuses: the machine asks so for
  acts without a gate and may ask once more after a refusal, to learn whose log the refusal goes to.
- `realm` and `tenant_id`: an owner is a tenant-realm principal bound to exactly one tenant; a team reviewer is a
  staff-realm principal (tenant_id None); `roles` come from the identity service's role resolver for that principal.

Blueprints: `load(tenant_id, blueprint_id) -> dict`, the content from the host's own store (never from the caller).
Validator: `(content) -> list` of error codes; empty means valid (services/blueprint validator).
Reviews: `verify(tenant_id, item_id, content, pinned_seq, pinned_head) -> dict`, a thin adapter over the PLT-013
`ReviewQueue.verify_evidence` using the `evidence_reader` service principal (Q-490).
Simulations: `load(tenant_id, simulation_id) -> dict`, the BPL-018 report from the host's own store.
Engine: `apply(tenant_id, kind, idempotency_key, content_digest, artifact_hash) -> "confirmed" | "failed" | "unknown"` and
`status(tenant_id, idempotency_key) -> same`, a thin adapter over the engine-adapter contract (idempotent by key);
`kind` is "sandbox" or "live". The machine never names or reaches the engine itself. The adapter applies exactly the
compiled artifact whose `integrity.contentHash` is `artifact_hash` (the one the tool set was checked with) or answers "failed".
The hash alone does not open the stored release (its store asks for the whole pin), so the adapter compiles the same plan
again with the same inputs and environment ("live" is production) and compares the hash.
Tool sets (OPR-021): `publish(tenant_id, kind, content)` and `verify(tenant_id, kind, content, release) -> dict` with
exactly the keys tenantId, blueprintId, kind (echoes), refusal (None, or "assistant_tools", "assistant_instructions",
"tools", "stored"), items (the ids of the assistants meant) and release ({revision, blueprintHash, artifactHash, inputsHash, setDigest},
None on a refusal); `services/operate/toolapi/publish.py` is that port. `publish` compiles the plan, makes its tools,
validates with them and with the instruction catalogue, refuses on BP-AST-014 and BP-AST-015 as on every error (Q-157,
Q-162), signs the set and stores it. `verify` reads the stored set back against the sealed release and validates again.
Blueprints, Reviews, Simulations and Owner approvals are asked again inside the log write that starts an apply: they answer
without writing to that log and without waiting for anybody who does. Until they have answered, every read of that tenant's
logs waits, and with it every tool call (`live_release`). So the host gives each of them a time limit of a few seconds and
raises when it is over, which refuses the apply. `live_release` reads all logs of the tenant on every call; a host that
keeps its answer drops it at every write to that tenant's logs.
Owner approvals: `verify(tenant_id, blueprint_id, content_digest, quote_digest, subject) -> dict` with exactly the keys tenantId,
blueprintId, contentDigest, quoteDigest (echoes), approvedBy (`subject` when that owner's sealed approval covers this
digest and quote, else None), blocked (a rejection, request for changes or hold), quoteCurrent (the quote is still the
live one) and blocksProduction (the live gap report has an uncovered, not analysed or partly covered statutory item, a quote that is not production eligible, or cannot be read; go-live and
any re-issue of a live apply refuse unless it is exactly False, BPL-071) and uncoveredItems (BPL-074: the list of ids
of the gap items that block production, uncovered, not analysed or partly covered statutory, each an identifier like `vat:vat.sa`, unique, at most 201 (a 201st id means the list was cut: go-live names the first 200 with the partial detail); empty when nothing
blocks, when only the quote is not production eligible, or when the gap report cannot be read; go-live refuses with BS-018 naming them, or BS-006 when none is named); a renderer shows `bs.error.BS-018` for exactly one named item and `bs.error.BS-018.some` for none or several; a thin adapter over services/discovery/owner_approval (DSC-009, ADR-0050 amendment). Never trusted from a caller.
Clock: `() -> int`, whole epoch seconds from the host clock (never the caller's).
Audit (optional): `audit(line)` with action, code, subject, tenant, blueprint. `tenant` is the company whose log gets the line;
None is the platform log. A host that wires a log must first have a place for those lines: the audit store (AUD-001)
refuses a line without a company, and an error of `audit` is swallowed, so the line would be lost without a sound.
A refusal that is not in the log of the company the call named has `detail` ("company=<id>", or "company=-" when that was
no company id). To learn whose log it is, the machine may ask `resolve(claims, step_up=False)` after it refused.
"""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("human", "agent", "service")
REALMS = ("tenant", "staff")
OWNER, REVIEWER, RUNNER = "owner", "team_reviewer", "build_runner"
ROLE_REALM = {OWNER: "tenant", REVIEWER: "staff", RUNNER: "staff"}


@dataclass(frozen=True)
class Principal:
    subject: str
    kind: str
    realm: str
    tenant_id: object  # str for a tenant-realm principal, None for staff
    roles: tuple
    step_up: bool
