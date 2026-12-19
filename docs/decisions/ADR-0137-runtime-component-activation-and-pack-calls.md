# ADR-0137: Runtime activation of components, and pack calls

Status: Proposed
Owner: partner
Approved by: pending. The founder answers quoted under "Founder answers" settle only what they say. This text needs both founders, Eldon's line-by-line record (Tier 3, ADR-0031) and a RULES 42 security review by a different model or founder

Plan ID: ERP-028 (slice S2). Internal document; it may name the engine (ADR-0016).

## Context
- `component.enable`, `component.configure` and `component.disable` write nothing on the engine. Eldon's lock on #674 refuses them outside dev and test until each has an engine write "or a recorded statement of which other layer enforces it" (`adapter/frappe_backend.py:119-126`, `adapter/engine.py:1214-1247`).
- The trading pack (`sales.trading_distribution@0.2.0`) has repeat-safe `create_*` calls since #827, but nothing in the runtime calls it.
- Capabilities list all three kinds as `supported` (`adapter/engine.py:92-96`, `:1065-1074`) while a production plan refuses them.
- An enable step carries only the id, version range and provenance, and the pack's manifest has no parameters. So there are two separate tracks:
  - **Switching on or off** is an apply step.
  - **A pack call** (`create_*`, `set_*`) is a person's business action. It goes through `execute_action` and the ERP-023 policy check (`adapter/engine.py:544-574`), never through apply.

Code paths here are under `apps/engine/change_engine/change_engine/`. "Production environment" means `CHANGE_ENGINE_ENV` is anything but an explicit dev or test value (`adapter/store_api.py:60-68`). "Production site" means the site's class. They are separate gates.

## Founder answers
Partner, 2026-12-19, card 9 "Five rules for switching on the trading features", answer "9. A" (accept all five). The rules as the card worded them:
- F1: "switching features on may be built before the approval step"
- F2: "it runs with the permissions of the person applying it"
- F3: "only the trading pack is allowed for now"
- F4: "conflicting values are refused"
- F5: "volume discounts are refused if the person can't see every discount rule"

Eldon, 2026-12-19T15:07:27Z on #674: "A: agreed, `component.enable` goes first (ERP-028)." This covers the order only (F1).

Eldon's condition on #827 item 5: this ADR lists "host clears the native message log" and "Pricing Rule concurrency control" as activation preconditions. See section 8.

Everything else below is a **proposal**.

## Decision

### 1. Fail closed per component id
- F3: in the production environment only `sales.trading_distribution` is allowed for now. The other 15 ids in the initial-build example, and `sales.price_list`, stay refused. So **every production initial build that lists them stays blocked**; this ADR does not lift that.
- Proposal: a registry in code maps a component id to its handler, exact version and manifest digest. Plan and `execute_step` both decide by kind **and** id. An id not in the registry is `unsupported_step_kind`, at plan and again before any session.
- Proposal: an enable step is accepted only if `subject.id`, the last pointer segment and `definition.id` are the same, and the artifact's `components` holds that id at the registered version and digest. Today nothing checks this: `_judge` compares ids for entities only (`adapter/engine.py:1348`), and contract 4.4 says nothing ties steps to components.
- Proposal: `component.configure` is refused for the trading pack everywhere, since it has no parameters. A version change is refused too, until a later decision covers upgrades.
- Proposal: in dev and test, other ids keep today's no-op, so the shared conformance cases do not move.
- The site-class gate stays as it is: a production site takes only `certified` or `regulated` components (`adapter/engine.py:58`), and the pack is `tested`. Registering the pack does not bypass this.

### 2. Honest capabilities (proposal)
- The list is computed from the same function plan uses, for the running environment. Production with an empty registry reports all three kinds `unsupported`, as contract section 13 asks. The same rule makes the other refused kinds (`approval.*`, `entity.set_property`, options) show as `unsupported` there too.
- Once the pack is registered there, `component.enable` and `component.disable` must be `supported`, because contract 4.3 makes plan reject any kind listed `unsupported`. `component.configure` stays `unsupported`.
- That entry then says more than is true for other ids. Plan stays the authority and refuses them per step, with no effect.
- **Eldon's to decide (contract wording):** an optional list of accepted component ids per kind in capabilities. Nothing here waits for it.

### 3. Activation identity and tenant scope (proposal)
- One row per `(tenant_id, component_id)` in an adapter-owned table in that tenant's own database. It holds: state (`enabled` or `disabled`), version, manifest digest, artifact id, revision, operation id, step number, acting member, time, and the previous value of the one setting enable changes.
- The tenant comes from the bound session or operation, never from step or call input. A missing row, an unreadable row or another tenant's row means **not enabled**.
- The table is created at provisioning or before the transaction starts, never inside it (creating a table commits implicitly).
- A pack call runs only if the row is `enabled`, the id is still in the registry at that version, and the site is `ready`.

### 4. Enable
- F2: the native write runs as the applying person's own engine user through `_execute_as_caller` (`adapter/frappe_backend.py:2321`), never Administrator, and our code passes no permission bypass. Saving Selling Settings also makes the engine's own hooks write display settings (Property Setters) with their own bypass; the saving person does not choose those values (read in a 15.131.0 copy; UNVERIFIED on 15.126.0, S8). The apply caller, operation id and resolved version are passed in by the adapter; `execute_step` does not receive them today (`:779`).
- Consequence of F2: only a caller of kind `user` can switch the pack on (`resolve_frappe_user`, `:2300`). **Support with a grant (production site) and `system` or agent callers (sandbox site) are refused**, although they may apply other changes. Q-919 asks whether support should ever have a way.
- Proposal: a wrong caller kind is refused with `permission_denied` before the operation starts. Missing write permission on Selling Settings is found in `check_ready`, so the run ends `failed_clean` with no step run. The permission is checked even when there is nothing to change, and again at the write.
- Enable sets `editable_price_list_rate` to 0 (no write if already 0) and writes the activation row, in **one** engine transaction. Enabling again at the same version changes nothing more.
- Phase 2 runs before roles are created (phase 7) and members synced. So the pack is normally enabled by a later artifact, after the person has the native role (ERP-008).

### 5. Disable (proposal)
- **Stops:** every new pack call, from the moment the row is committed. A call already holding the row lock finishes first. An approved call not yet run is refused.
- **Stays:** all native records and their effect. Price lists, prices, discounts, credit limits and commission rates keep working, and manual rate editing stays off. The interface must not suggest otherwise.
- Read-back of earlier calls still works. Switching on again follows section 4 in full.
- **Enforcing layer, as Eldon's lock asks:** disable has no native write. The activation row, checked before admission and again inside the call's transaction, enforces it.
- Disable needs no native permission; the apply authorisation covers it. It is accepted for the registered id at any version, so switching off always works.
- **Compensation in the same run** is different: if a later step fails, undoing the enable also puts back the previous setting value, as the same person, in the same transaction as the row. If that fails, the run ends `recovery_required`. A later disable or rollback leaves the setting at 0, because loosening a price control must be a person's own choice.

### 6. Pack calls
- The call runs as the submitting person (`adapter/engine.py:570-574`), with no elevated path. No policy row means no call. Enforcing price lists is part of enable only, not a separate call.
- **Order inside one engine transaction (proposal):**
  1. End any open transaction, then lock the activation row as the first statement, with a bounded wait. Check it is `enabled`.
  2. Insert an operation row as `started`.
  3. Check target revisions, then run the one pack method.
  4. Set the operation row to `done` with the record id, then commit. Only then return.
- **Operation identity (proposal):** the operation row is unique on `(tenant, submitter, idempotency key)`, compared exactly (case-sensitive), and holds the action id, request id and payload hash. It holds no customer values.
- **Where it commits:** in the same engine transaction as the native write, through `frappe.db`. It cannot live in the operation store, which has its own connection (`adapter/mariadb_store.py:107-130`).
- This departs from the slice plan, which suggested finding the effect by its natural key. ERP-029 accepts `applied` only with the exact request id and payload hash (`guarded_apply/action_outcome_reconciler.py:317-335`). A matching price list cannot prove which request made it.
- Q-310 keeps "direct database writes" forbidden. We read that as business records; the adapter already writes its own state table this way (`adapter/frappe_backend.py:563-601`). Eldon answered Q-310, so his review must confirm this reading.
- **Same idempotency key again:** the policy store refuses it as `replay` (`guarded_apply/action_policy_store.py:252-262`), with no effect. It does not return the earlier result. ADR-0069 (2.14, 4.2) needs a retried gateway write to get the stored outcome, so a live route also needs the Tool API's deduplication store in front (Q-613). This ADR does not build that store.
- **Conflict rule.** F4: same record key, different values is refused with `TRD-CONFLICT` and no write. Same values return the existing record id with no second record (built in S1). Proposal: a `set_*` call is refused if the record changed since the revision that was reviewed. Changing an existing price is a new action that needs its own policy row.
- **Hidden duplicates.** F5: `create_volume_discount` is refused unless the person can see every discount rule. Proposal for the test: read access comes from a role, and the engine adds **no** row limit for this person on Pricing Rule (no user permission on any linked record such as Company or Item, no owner-only rule, no sharing-only access, no permission hook). If that cannot be determined, refuse. So a manager limited to one company cannot create volume discounts. Proposal, beyond F5: the same test for `create_item_price`, because the native check misses a hidden price with another start date.
- **Concurrency (proposal):** every pack call takes the same row lock, so one tenant's calls run one at a time and each reads fresh data after the lock. This is the "Pricing Rule concurrency control". It does not cover writers outside the pack: no other path may write these records until it uses these calls or this lock. That includes the planned `price_list.update` and `customer.update` tools (Eldon's lane).

### 7. Recovery
Both tracks are ADR-0028 class 2 (configuration). Nothing is ever retried automatically.

**Enable and disable steps**

| Interrupted | What is true | Result |
|---|---|---|
| Before the first step | nothing written | `rejected` or `failed_clean` |
| Error before commit, rollback proven by re-reading the row | nothing written by this step | earlier steps compensated |
| Error, rollback not proven | unclear | `recovery_required` |
| Worker dies before commit | neither setting nor row changed | `recovery_required` when the lease expires |
| **Worker dies after commit, before the step journal** (`adapter/engine.py:2087`) | setting and row both changed; the row carries this operation id | `recovery_required` |
| Worker dies after the journal, before the outcome | as above, and the journal lists the step | `recovery_required` |

The operator reads the activation row: this operation id means the step took effect, anything else means it did not. They then follow `docs/runbooks/adapter-recovery-required.md`; S7 adds this row and the setting to it, because `export_config` shows neither. While the site is blocked, pack calls are refused.

**Pack calls**

| Interrupted | Operation row | Outcome |
|---|---|---|
| Refused or failed before commit, row proven absent after rollback | none | `failed`; a new request is allowed |
| Worker dies before commit | none | `unknown`, then `failed` once the reader has closed the key |
| **Worker dies after commit, before the outcome is recorded** | `done` | `unknown`, then `applied` by read-back; no second effect |
| Reply to the commit lost | `done` or none | `unknown`, then settled by the row |
| An engine hook committed part-way | `started` | stays `unknown`; a person decides (ERP-032) |

- **Closing the key (proposal):** `failed` needs proof that no late commit can follow. After the handler deadline, the reader inserts a `closed` row under the same unique key. A late call then hits that key and rolls back. If the insert finds `done`, the answer is `applied`. If it finds `started`, or waits too long, the answer is `pending`. Before the deadline the answer is always `pending`. The `closed` row is the only thing the reader writes. ERP-029 describes its engine view as read-only (`guarded_apply/action_outcome_reconciler.py:135`), so S6 must update that design note (our row) and have the change reviewed.
- The outcome is recorded `failed` directly only when the transaction was rolled back and the row is proven absent. Every other error is `unknown`.

### 8. Before production accepts anything
The production registry ships **empty**. The trading id is added by its own last change, only when all of these hold:
1. The recovery tests of section 7 pass (S7).
2. The native bench tests pass (S8). Proposal: this is stricter than the slice plan, which registered in S7. Several facts below are UNVERIFIED until S8, and ADR-0028 promises atomicity only where shown.
3. **Host clears the native message log** on every path, success or refusal, before anything leaves the call. Callers get only the `TRD-*` key.
4. **Pricing Rule concurrency control** (section 6) is built and its bench test passes.
5. Both founders have accepted this ADR and the security review is recorded.

Before any customer can make a pack call, also: the pack is certified for production sites (section 1), the policy rows exist (Eldon), native roles are mapped (ERP-008), discount caps and rule overlap are settled (pack README), and the ERP-029 live-handler gate is met, including a real anchor store. Each has its own gate: without certification, a policy row, native permission or a served route there is no call. Discount caps and overlap have no automatic gate yet, so S2b must not enable the volume discount row before they are settled.

Until then dev and test run the real handler for the trading id. A sandbox-class site on a production host is refused like any other, since Eldon's lock follows the environment.

## Which tests prove each rule
Names are from the slice plan; **new** marks one this ADR adds.

| Rule | Basis | Tests |
|---|---|---|
| Per-id refusal | F3 + proposal | S4: `test_unknown_component_enable_refused_in_production_at_plan`, `test_unknown_component_refused_before_session`, `test_registered_component_accepted_only_by_id_not_by_kind`, `test_subject_id_pointer_mismatch_refused`; new `test_version_or_digest_not_registered_refused` |
| Capabilities | proposal | S4: `test_capabilities_do_not_advertise_component_kinds_in_production`; new `test_capabilities_match_plan_for_every_component_kind` |
| Tenant scope | proposal | S5a: `test_state_row_keyed_by_tenant`, `test_other_tenant_row_invisible` |
| Caller's permissions | F2 | S5b: `test_enable_runs_without_elevation`, `test_enable_refused_when_approver_lacks_settings_write`; new `test_enable_refused_for_support_system_and_agent`; S6: `test_handler_runs_as_caller_never_administrator`; S8: `test_native_caller_without_permission_denied_no_write` |
| Disable, compensation | proposal | S5b: `test_disable_leaves_native_records`, `test_pack_call_refused_after_disable`; new `test_compensated_enable_restores_previous_setting`, `test_disable_waits_for_running_call` |
| Operation identity | proposal | S6: `test_readback_applied_for_matching_record` (by operation row), `test_readback_pending_on_mismatch`, `test_same_key_second_call_no_second_effect`; new `test_native_write_and_operation_row_commit_together`, `test_late_commit_refused_after_key_closed` |
| Conflict | F4 | S1 (merged): `test_item_price_rate_conflict_refused_no_write` and the other S1 tests; new `test_set_call_refused_on_stale_revision` |
| Hidden duplicates | F5 + proposal | new `test_volume_discount_refused_when_rules_not_all_visible` (user permission on Company, on Item, owner-only, shared-only, unreadable); S8: `test_native_item_price_hidden_duplicate_blocked_by_native_check` |
| Concurrency | proposal | S8: `test_native_concurrent_volume_discounts_outcome_recorded`, changed to require one rule and one refusal |
| Recovery | ADR-0028 + proposal | S7: the `test_enable_crash_*`, `test_disable_crash_*` and `test_call_*` cases, one per table line, with two changed: a worker death at any point in an apply ends `recovery_required`, and the same key is refused, not answered from store |
| Message log | Eldon, #827 | new `test_native_message_log_empty_after_call`, for success and each refusal (S6, S8) |
| Production last | proposal | `test_production_registry_accepts_trading_only`, moved to the change that adds the entry |

## Eldon's half (named, not decided here)
- Contract wording: what `component.*` does, the caller rule for enable (4.2), and any id list in capabilities.
- Action-policy rows (SEC-019) for price list, item price, volume discount, credit limit, commission rate and sales team. ADR-0027 already makes setting a limit a human floor action.
- The fixture move from `sales.price_list` to the trading pack, and whether the old id stays beside it. His row, or ours with `Cross-lane: approved by eldon`.

## Alternatives rejected
- Elevated write for enable, like other structural steps: against F2 and the pack's own rule.
- A custom field on native records for the operation id: changes built-in records, and a repeat that returns an existing record has nowhere to store the second request.
- Updating on conflict: against F4.
- Restoring manual rate editing on every disable: would quietly loosen a price control.

## Consequences
- S2b and S4 to S8 can be built from these rules. S5a also adds the operation table; S6 needs no third journal.
- The row stays one row. Proposal for `docs/PLAN.md`, in a later change: add ERP-029 to Depends (same owner). ERP-028 can close with the in-memory anchor, because SEC-008 is Eldon's row in the same gate (ADR-0025); live calls still wait for the real one.
- Pack calls for one tenant queue behind each other. These are rare setup actions, so this is acceptable.
- Someone with direct write access to the tenant database could forge an activation or operation row. This ADR does not change that limit.
- **UNVERIFIED until S8:** that no native hook on these records commits part-way; that saving Selling Settings has no unwanted side effect; that the row-limit test sees every kind of limit; Item Price duplicate behaviour. Read only in an engine copy at 15.131.0, not the pinned 15.126.0: the engine refuses table changes after a write in the same transaction, and adds user, owner, share and hook limits in one place (`frappe/model/db_query.py`, `build_match_conditions`).

## Supersedes
None. Applies ADR-0028 and ADR-0027 to components.
