# ADR-0137: Runtime activation of components, and pack calls

Status: Accepted
Owner: partner
Approved by: both founders, on the text at `82d9f3727`. Partner: "A" (accept), 2026-12-23, [PR #883 comment](https://github.com/EldonsLogic/Orrery/pull/883#issuecomment-8006420638). Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Line-by-line record of the same head: [review on #883](https://github.com/EldonsLogic/Orrery/pull/883#pullrequestreview-6485864140). RULES 42 security review: PASS, [review on #883](https://github.com/EldonsLogic/Orrery/pull/883#pullrequestreview-6485579382). The word is recorded in the session log `docs/log/` (slug `answers-on-general-word`).

Plan ID: ERP-028 (slice S2). Internal document; it may name the engine (ADR-0016).

## Context
- `component.enable`, `component.configure` and `component.disable` write nothing on the engine. Eldon's lock on #674 refuses them outside dev and test until each has an engine write "or a recorded statement of which other layer enforces it" (`adapter/frappe_backend.py:119-126`, `adapter/engine.py:1214-1247`).
- The trading pack (`sales.trading_distribution@0.2.0`) has repeat-safe `create_*` calls since #827, but nothing in the runtime calls it.
- Capabilities list all three kinds as `supported` (`adapter/engine.py:92-96`, `:1065-1074`) while a production plan refuses them.
- An enable step carries only the id, version range and provenance, and the pack's manifest has no parameters. So there are two separate tracks:
  - **Switching on or off** is an apply step.
  - **A pack call** (`create_*`, `set_*`) is a person's business action. It goes through `execute_action` and the ERP-023 policy check (`adapter/engine.py:544-574`), never through apply.

Code paths here are under `apps/engine/change_engine/change_engine/`. "Production environment" means `is_production` says so (`adapter/store_api.py:60-68`): `CHANGE_ENGINE_ENV` is anything but an explicit dev or test value. One exception: with the variable unset and test hooks on, the adapter counts as non-production, while the engine backend, which never sees the hooks, still counts as production (`self._production` in the constructor, `adapter/frappe_backend.py`) and refuses. "Production site" means the site's class. They are separate gates.

## Founder answers
Partner, 2026-12-19, card 9 "Five rules for switching on the trading features", answer "9. A" (accept all five). The rules as the card worded them:
- F1: "switching features on may be built before the approval step"
- F2: "it runs with the permissions of the person applying it"
- F3: "only the trading pack is allowed for now"
- F4: "conflicting values are refused"
- F5: "volume discounts are refused if the person can't see every discount rule"

Our reading of F4: it answers question 8 of the slice plan, which is about the `create_*` calls and their record keys. We apply it to those calls only.

Partner, 2026-12-20, card 11 "May our support staff switch the trading pack on for a customer?", answer "11. A". Option A as the card worded it: "no, the customer's own person does it. It then always runs with that person's permissions." (Q-928). The card did not name system or agent callers.

Eldon, 2026-12-19T15:07:27Z on #674: "A: agreed, `component.enable` goes first (ERP-028)." This covers the order only (F1).

Eldon's condition on #827 item 5: this ADR lists "host clears the native message log" and "Pricing Rule concurrency control" as activation preconditions. See section 8.

Partner, 2026-12-20, card "Who may switch the trading pack off", answer "1. A" (F6). The card asked: may a person who cannot edit the selling settings switch the pack off? Option A as the card worded it: "accept as designed, switching off only takes access away". Eldon accepts this rule (item 3 of his line-by-line review of this ADR at e6ab79c0, 2026-12-20).

Eldon, 2026-12-20, on #883:
- Q-920: "(a). The two adapter-owned tables (activation and operation rows) are allowed as the only exception; the ban on direct writes still covers all business records."
- His concurrency condition from #827: "the pack-call lock together with the section 8 list of other writers meets it. Each other writer must take the same lock, be closed on tenant sites, or be accepted by name by both founders before production."

Q-929, how an activation moves to a new version or digest, answered (a) by both founders: Eldon on #883, 2026-12-20: "(a). After a component moves to a new digest, a person at the customer switches it on again." The partner, 2026-12-23, card 2 "Who switches the trading pack back on after we release a new version of it?", answer "2. A": "a person at the customer does it, so nothing changes without them".

Everything else below is a **proposal**.

## Decision

### 1. Fail closed per component id
- F3: in the production environment only `sales.trading_distribution` is allowed for now. The other 15 ids in the initial-build example, and `sales.price_list`, stay refused. So **every production initial build that lists them stays blocked**; this ADR does not lift that.
- Proposal: a registry in code maps a component id to its handler, exact version, manifest digest and **trusted certification level** (the level in the manifest with that digest). It changes only by a reviewed code change. Plan and `execute_step` both decide by kind **and** id. An id not in the registry is `unsupported_step_kind`, at plan and again before any session.
- Proposal: an enable **or disable** step is accepted only if `subject.id`, the last pointer segment and `definition.id` are the same, so the document cannot drop one id while the row switches off another. Enable also needs that id in the artifact's `components` at the registered version and digest. Disable does not, because the target revision no longer lists the component. Today nothing checks this: `_judge` compares ids for entities only (`adapter/engine.py:1348`), and contract 4.4 says nothing ties steps to components.
- Proposal: `component.configure` is refused for the trading pack everywhere, since it has no parameters. Q-929 is the decision that covers upgrades; a version change is refused until its re-enable rule is built (slice S9, section 8). **A change of digest or certification level counts like a version change**, also at the same version: the digest covers the whole manifest, its level and `reviewedBy` included (ADR-0106 item 1). That includes disable and then enable: if a row exists, enabled or disabled, enable needs the version and digest the row holds. So once the registry's digest changes, every pack call and every enable for an older row is refused, and so is undoing or rolling back a disable. Only disable still works. **A row moves only when a person of that customer switches the pack on again** (Q-929, both founders), with their own permissions and under all of section 4. The rule that lets enable replace the version and digest on an older row is not built yet; until it is, such an enable stays refused and section 8 gates the change.
- Proposal: an **initial build** (`blueprint.base` is null) that enables the pack is refused at plan with `unsupported_step_kind`. At phase 2 the person may have no engine user or role yet, and the whole build would end `failed_clean`. The pack is switched on by a later artifact. A compiler rule that leaves the pack out of an initial build is Eldon's to decide; without it such a build is refused, not half-run.
- Proposal: in dev and test, other ids keep today's no-op, so the shared conformance cases do not move.
- The site-class gate stays: a production site takes only `certified` or `regulated` components (`adapter/engine.py:58`), and the pack is `tested`. But that gate trusts the level written in the artifact, which is the sender's claim: it stops a mistake, not a forgery (`adapter/engine.py:926-927`, contract 4.4). Proposal: for a registered id, plan and execute also check the registry's trusted level against the site's class. Both levels must be allowed. So an artifact that calls the `tested` pack `certified` is refused on a production site.

### 2. Honest capabilities (proposal)
- The list is computed from the same function plan uses, for the running environment. Production with an empty registry reports all three kinds `unsupported`, as contract section 13 asks. The same rule makes the other refused kinds (`approval.*`, `entity.set_property`, options) show as `unsupported` there too.
- Once the pack is registered there, `component.enable` and `component.disable` must be `supported`, because contract 4.3 makes plan reject any kind listed `unsupported`. `component.configure` stays `unsupported`.
- That entry then says more than is true for other ids. Plan stays the authority and refuses them per step, with no effect.
- **Eldon's to decide (contract wording):** an optional list of accepted component ids per kind in capabilities. Nothing here waits for it.

### 3. Activation identity and tenant scope (proposal)
- One row per `(tenant_id, component_id)` in an adapter-owned table in that tenant's own database. It holds: state (`enabled` or `disabled`), version, manifest digest, artifact id, revision, operation id, step number, phase (`execute` or `compensate`), acting member, time, and what was there before: the previous state, the previous version and manifest digest, and the previous value of the one setting enable changes. S5a creates the table with all of these fields.
- The tenant comes from the bound session or operation, never from step or call input. A missing row, an unreadable row or another tenant's row means **not enabled**.
- The table is created at provisioning or before the transaction starts, never inside it (creating a table commits implicitly).
- A pack call runs only if the row is `enabled`, the id is still in the registry at the row's version **and digest**, and the site is `ready`.
- `ready` is read from the adapter's own store (`adapter_sites`), never from the copy in the state table, which can lag behind a running apply. It is read before admission and again, fresh, right after the call takes the row lock. The second read matters: enable commits its row while the site is still `applying`, and no pack call may run until that apply has finished. An apply that starts after the second read waits for the call at the enable or disable step; its other steps do not wait.

### 4. Enable
- F2: the native write runs as the applying person's own engine user through `_execute_as_caller` (`adapter/frappe_backend.py`), never Administrator, and our code passes no permission bypass. Saving Selling Settings also makes the engine's own hooks write display settings (Property Setters) with their own bypass; the saving person does not choose those values (read in a 15.131.0 copy; UNVERIFIED on 15.126.0, S8). The apply caller, operation id and resolved version are passed in by the adapter; `execute_step` does not receive them today.
- Only a caller of kind `user` can switch the pack on (`resolve_frappe_user`). **Support is refused, also with a grant:** that is the partner's answer on card 11 (Q-928), no longer only a proposal. **`system` and agent callers (sandbox site) are refused too:** the card did not name them, so that stays a proposal that follows from the mechanism. All of them may apply other changes.
- Proposal: a wrong caller kind is refused with `permission_denied` before the operation starts. Missing write permission on Selling Settings is found in `check_ready`, so the run ends `failed_clean` with no step run. `check_ready` gets no caller today (`adapter/engine.py:2017-2020`); S5b passes it. The permission is checked even when there is nothing to change, and again at the write.
- In **one** engine transaction, enable:
  1. locks the activation row (inserting it as `disabled` if absent), re-checks the person as in section 6, and reads the row and the setting;
  2. if something must change, writes to the row the operation id, artifact, step number, phase `execute` and the previous state, version, digest and setting, with the state still unchanged;
  3. sets `editable_price_list_rate` to 0 by a native save (no write if already 0);
  4. sets the row to `enabled` last.

  So if a native hook ever commits part-way (UNVERIFIED, S8), the row already shows which operation touched the setting and what it was before. Disable and pack calls also lock the row first.
- Enabling again when the row is `enabled` at the registered version and digest and the setting is 0 writes nothing, and the row keeps its old operation id. If someone had loosened the setting, enable puts it back to 0 and the row takes the new id.
- **Moving an older row (Q-929, slice S9).** Once the re-enable rule is built, an enable at the registered version and digest moves a row that holds another version or digest, **also when that row is already `enabled`** and the setting is already 0. That counts as a change: all steps above run, the previous version and digest are stored, and the new ones are written with the state in the last step. All other rules of this section hold: the caller is a person of that customer, with their own permissions. Only an enable step moves a row; undoing a disable does not. Until S9 is built such an enable is refused (section 1).
- The person needs the native role first (ERP-008), so enable comes in an artifact after the initial build (section 1).

### 5. Disable (proposal)
- **Stops:** every new pack call, from the moment the row is committed. A call already holding the row lock finishes first. An approved call not yet run is refused.
- **Stays:** all native records and their effect. Price lists, prices, discounts, credit limits and commission rates keep working, and manual rate editing stays off. The interface must not suggest otherwise.
- Read-back of earlier calls still works. Switching on again follows section 4 in full.
- **Enforcing layer, as Eldon's lock asks:** disable has no native write. The activation row, checked before admission and again inside the call's transaction, enforces it.
- Disabling a pack that has no row, or is already `disabled`, writes nothing. It is accepted for the registered id at any version, so switching off always works.
- **Disable checks no permission of the person (F6, both founders).** Proposal, beyond F6: the same holds for rolling back an enable, which is a disable, and for the caller kinds named next. Only the apply rule of contract 4.2 applies, and it looks at the kind of caller (`adapter/engine.py:857-862`): a user, or support with a grant, on a production site; also an agent or system caller on a sandbox site. Reason: disable has no native write for the engine to check, it only takes access away, and switching off must always work. So a user without write permission on Selling Settings can switch the pack off, if the control plane lets them apply. F2 is about switching on; we do not read it as covering this. An agent or system caller can therefore stop the pack on a sandbox, as it can apply other changes there, but cannot switch it on again (section 4).
- A later disable or rollback leaves the setting at 0, because loosening a price control must be a person's own choice.

**Undoing a step in the same run (compensation, proposal).** Undoing an enable is itself a `component.disable` step (`adapter/engine.py:2157-2163` with a stored inverse, `:2172-2173` without), and the backend cannot tell the two apart today. So the adapter passes the phase (`execute` or `compensate`) with the caller and operation id.
- **Undo an enable that changed something** (the row carries this operation id): put back the previous setting, row state, version and digest, as the same person, in one transaction. After the undo of a move the row holds the old version and digest again, so pack calls stay refused.
- **Undo a step that changed nothing** (the row carries another id, or there is no row): the backend writes nothing. So a repeated enable leaves the pack on, and a repeated disable is never turned into an enable.
- **Undo a disable that changed something:** this is an enable, under the caller and permission rules of section 4. If the caller may not enable (support, system, or a person without the native permission), the run ends `recovery_required` and the pack stays off. Support may therefore disable, but cannot undo it.
- **Every undo that writes** keeps the operation id and the previous values already on the row (it does not write them again), and writes `compensate` last.
- **Proof:** the export hash covers neither the row nor the setting, so a wrong undo could still report `compensated`. The backend must re-read both after the commit and raise if either differs from what it meant to leave. Any such error, or an export hash that differs, ends `recovery_required`.

### 6. Pack calls
- The call runs as the submitting person (`adapter/engine.py:570-574`), with no elevated path. No policy row means no call. Enforcing price lists is part of enable only, not a separate call.
- **Order inside one engine transaction (proposal):**
  1. Roll back any open transaction (never commit it), then lock the activation row as the first statement, with a bounded wait. Check the row, the registry and the site state (section 3). Then read again, from the database, that the person's engine user is still enabled; if not, roll back and refuse with `permission_denied`. The check in `resolve_frappe_user` (`adapter/frappe_backend.py`) runs before the wait, and member sync does not take this lock. S8 also checks that a role removed during the wait is seen (UNVERIFIED). A change after this point does not stop a running call.
  2. Insert an operation row as `started`.
  3. Check target revisions, then run the one pack method.
  4. Set the operation row to `done` with the record id, then commit. Only then return.
- **Operation identity (proposal):** the operation row is unique on `(tenant, submitter, idempotency key)`, compared byte for byte, and holds the action id, request id and payload hash, and after the call the record id. It holds no customer values beyond the record id. For a Price List that id is the name the customer chose, so a privacy review must count it as customer data. The three key columns are binary (`VARBINARY`, UTF-8 bytes). A case-sensitive text column is not enough: where a collation ignores trailing spaces, a unique index treats `k` and `k ` as one key ([MariaDB, VARCHAR](https://mariadb.com/docs/server/reference/data-types/string-data-types/varchar), accessed 2026-12-20), while the admission store keeps them apart. A binary column compares by byte value ([MariaDB, VARBINARY](https://mariadb.com/docs/server/reference/data-types/string-data-types/varbinary), accessed 2026-12-20); on our engine this is UNVERIFIED until S8.
- **Where it commits:** in the same engine transaction as the native write, through `frappe.db`. It cannot live in the operation store, which has its own connection (`adapter/mariadb_store.py:107-130`).
- This departs from the slice plan, which suggested finding the effect by its natural key. ERP-029 accepts `applied` only with the exact request id and payload hash (`guarded_apply/action_outcome_reconciler.py:317-335`). A matching price list cannot prove which request made it.
- Q-310 keeps "direct database writes" forbidden. We read that as business records; the adapter already writes its own state table this way (`persist_site_state`, `adapter/frappe_backend.py`). Eldon confirmed this (**Q-920**, 2026-12-20): the activation and operation tables are the only exception.
- **Same idempotency key again:** the policy store refuses it as `replay` (`guarded_apply/action_policy_store.py:252-262`), with no effect. It does not return the earlier result. ADR-0069 (2.14, 4.2) needs a retried gateway write to get the stored outcome, so a live route also needs the Tool API's deduplication store in front (Q-613). This ADR does not build that store.
- **Conflict rule.** F4, for `create_*` calls: same record key, different values is refused with `TRD-CONFLICT` and no write. Same values return the existing record id with no second record (built in S1). The `set_*` calls are different: `set_credit_limit` and the others replace an existing value by design. Proposal for them: refused if the record changed since the revision that was reviewed. Changing an existing price is a new action that needs its own policy row.
- **Hidden duplicates.** F5: `create_volume_discount` is refused unless the person can see every discount rule. Proposal for the test: read access comes from a role, and the engine adds **no** row limit for this person on Pricing Rule (no user permission on any linked record such as Company or Item, no owner-only rule, no sharing-only access, no permission hook). If that cannot be determined, refuse. So a manager limited to one company cannot create volume discounts. Proposal, beyond F5: the same test for `create_item_price`, because the native check misses a hidden price with another start date.
- **Concurrency (proposal):** every pack call takes the same row lock, so one tenant's calls run one at a time and each reads fresh data after the lock. This is our proposal for the "Pricing Rule concurrency control". **It controls pack calls only.** It does not stop any other writer of the same records: data import, a promotional scheme (which creates rules itself, UNVERIFIED), support or an administrator working in the engine, or the planned `price_list.update` and `customer.update` tools (Eldon's lane). Section 8 gates those. Eldon confirmed that the lock together with that list meets his condition (2026-12-20).
- **How a refusal reaches the caller (proposal, part of S6).** As built it cannot. `_execute_as_caller` turns every error except a permission error into `engine_unavailable` (`adapter/frappe_backend.py`), and so does `execute_action` (`adapter/engine.py:573`). That code is retryable (`adapter/engine.py:90`), and the retry is then refused as a replay. The outcome is also recorded as `unknown`, because only `ActionEffectFailed` records `failed` (`guarded_apply/action_policy_enforcer.py:497`). So S6 must:
  1. catch `TradingError` and a native permission error in the handler, roll back, and re-read to prove the operation row is absent;
  2. only then raise `ActionEffectFailed` with the `TRD-*` key. If the proof fails, the outcome stays `unknown`;
  3. let that error through both layers as a non-retryable refusal. A permission error stays `permission_denied`. For the rest, `invalid_request` is the closest existing code; a better code, and a field for the `TRD-*` key (`reasonCode` takes lower-case plan codes only, `contracts/engine-adapter/error.schema.json:31`), are contract wording and Eldon's to decide.

### 7. Recovery
Both tracks are ADR-0028 class 2 (configuration). Nothing is ever retried automatically.

**Enable and disable steps**

| Interrupted | What is true | Result |
|---|---|---|
| Error before the first step | nothing written | `rejected` or `failed_clean` |
| Worker dies before the first step, after the lock is taken | nothing written | `recovery_required` when the lease expires |
| Error before commit, rollback proven by re-reading the row and setting | nothing written by this step | earlier steps compensated (note below) |
| Error, rollback not proven | unclear | `recovery_required` |
| Worker dies before commit | neither setting nor row changed | `recovery_required` when the lease expires |
| A native hook commits part-way, then an error or a worker death (UNVERIFIED, S8) | the row carries this operation id; the setting may have changed; the state has not | `recovery_required` |
| **Worker dies after commit, before the step journal** (`adapter/engine.py:2087`) | setting and row both changed; the row carries this operation id | `recovery_required` |
| Worker dies after the journal, before the outcome | as above, and the journal lists the step | `recovery_required` |
| Worker dies while undoing, before that commit | still as the step left it: this operation id, phase `execute` | `recovery_required` |
| Worker dies after the undo commit, before the outcome | setting and row are back; this operation id, phase `compensate` | `recovery_required` |

Note: the adapter compensates only when the error says `side_effect_free` (`adapter/engine.py:2077`), and `_execute_as_caller` drops that mark (`adapter/frappe_backend.py`). S5b must keep it, and set it only after the rollback is proven.

**What the operator reads:** operation id, phase and state **together**, plus the live setting. The id alone is not enough.

| Row | Meaning |
|---|---|
| This operation id, phase `execute` | the step took effect, or stopped part-way, and was not fully undone. Compare the state and the live setting with the previous values on the row; the state says whether the pack is on |
| This operation id, phase `compensate` | the step took effect and was undone |
| Another id, or no row | this operation left nothing here: it never ran, was rolled back, or was an enable or disable that changed nothing |

**Repair:** the operator follows `docs/runbooks/adapter-recovery-required.md`. The site may be cleared only when the row and the setting are also back as they were before this operation. Only a row with **this operation id and phase `execute`** is repaired; with phase `compensate` it is already back, and another id is not this operation's. The artifact and step number on the row say which step it was:
- **An enable:** two people set the row and the setting back to the previous values the row holds, in one transaction, mark the row `compensate` last, and record it. The setting goes back through a **native save** of Selling Settings, never a direct table write, so that the engine's hooks also put the display settings back (UNVERIFIED, S8). It passes no permission bypass; S7 names whose engine user saves it (proposal).
- **A disable:** they do the same, only with the agreement of a person who may switch the pack on (proposal); otherwise the site stays blocked.

S7 adds these steps to the runbook, because `export_config` shows neither value. While the site is blocked, pack calls are refused.

**Pack calls**

| Interrupted | Operation row | Outcome |
|---|---|---|
| Refused or failed before commit, row proven absent after rollback (needs the S6 mapping in section 6) | none | `failed`; a new request with a new key is allowed |
| Worker dies before commit | none | `unknown`, then `failed` once the reconciler has closed the key |
| **Worker dies after commit, before the outcome is recorded** | `done` | `unknown`, then `applied` by read-back; no second effect |
| Reply to the commit lost | `done` or none | `unknown`, then settled by the row |
| An engine hook committed part-way | `started` | stays `unknown`; a person decides (ERP-032) |

- **Closing the key (proposal):** `failed` needs proof that no late commit can follow. The proof is a `closed` row inserted under the same unique key: a late call then hits that key and rolls back.
  - The reader cannot do this safely alone. It gets only (tenant, submitter, key), not the admission time, and today it is called before the deadline is checked (`guarded_apply/action_outcome_reconciler.py:309-314`, `:323`). It could close the key of a call still waiting for the row lock.
  - So the reader stays read-only: `done` is `applied`, `closed` is `not_applied`, and no row or `started` is `pending`.
  - S6 adds a second function to the reconciler, `close_key`. The reconciler, which knows the admission time, calls it only once the handler deadline has passed and the answer is still `pending`. It commits the `closed` row first, then answers `not_applied`. If the insert finds `done` it answers `applied` (with the same exact check of request id and payload hash), if it finds `closed` `not_applied`, and if it finds `started` or waits too long `pending`.
  - A call still waiting for the lock at the deadline may therefore fail. That is safe: nothing was written. `close_key` writes only that one row. ERP-029 calls its engine view read-only (`guarded_apply/action_outcome_reconciler.py:135`), so S6 updates that design note (our row) and has the change reviewed.
- The outcome is recorded `failed` directly only when the transaction was rolled back and the row is proven absent. Every other error is `unknown`.
- A repeated key behaves differently on the two tracks. A pack call with a used key is refused as a replay. An apply with a used key and the same input gets its stored outcome back, with no second run.

### 8. Before production accepts anything
The production registry ships **empty**. The trading id is added by its own last change, only when all of these hold:
1. The recovery tests of section 7 pass (S7).
2. The native bench tests pass (S8). Proposal: this is stricter than the slice plan, which registered in S7. Several facts below are UNVERIFIED until S8, and ADR-0028 promises atomicity only where shown.
3. **Host clears the native message log** on every path, success or refusal, before anything leaves the call. Callers get only the `TRD-*` key.
4. **Pricing Rule concurrency control** (section 6) is built and its bench test passes. Because it covers pack calls only, S8 also records a list of every other way to write price lists, item prices, pricing rules and the customer, sales person and sales order fields the pack sets. Each one must take the same lock, be closed to everyone on tenant sites, or be accepted by name by both founders (Eldon, 2026-12-20).
5. Q-920 is answered in favour of the operation and activation rows (done, 2026-12-20).
6. Both founders have accepted this ADR and the security review is recorded.

Before any customer can make a pack call, also: the pack is certified for production sites (section 1), the policy rows exist (Eldon), native roles are mapped (ERP-008), discount caps and rule overlap are settled (pack README), and the ERP-029 live-handler gate is met, including a real anchor store. Each has its own gate: without certification, a policy row, native permission or a served route there is no call. Discount caps and overlap have no automatic gate yet, so S2b must not enable the volume discount row before they are settled.

Until then dev and test run the real handler for the trading id. A sandbox-class site on a production host is refused like any other, since Eldon's lock follows the environment.

**Before the registry's version, digest or level changes while rows exist**, in any environment, dev and test included: the re-enable rule (Q-929, sections 1 and 4) is built as **slice S9**, after S5b and S8, and its tests pass, on the bench too: `test_reenable_moves_enabled_row_to_registered_digest`, `test_reenable_moves_disabled_row_to_registered_digest`, `test_reenable_refused_for_support_system_and_agent`, `test_reenable_stores_previous_version_and_digest`, `test_undo_of_reenable_restores_previous_version_and_digest`, `test_pack_call_refused_until_row_moved` and `test_undo_of_disable_does_not_move_row`. Certifying the pack is such a change, because its manifest says `tested` with no reviewer today. So this gate comes before the certification named above.

## Which tests prove each rule
Names are from the slice plan; **new** marks one this ADR adds.

| Rule | Basis | Tests |
|---|---|---|
| Per-id refusal | F3 + proposal | S4: `test_unknown_component_enable_refused_in_production_at_plan`, `test_unknown_component_refused_before_session`, `test_registered_component_accepted_only_by_id_not_by_kind`, `test_subject_id_pointer_mismatch_refused`; new `test_version_or_digest_not_registered_refused`, `test_disable_id_mismatch_refused`, `test_false_certified_claim_refused_on_production_site`, `test_initial_build_with_pack_refused_at_plan`, `test_enable_at_other_version_after_disable_refused`, `test_enable_at_other_digest_refused_while_row_exists` |
| Capabilities | proposal | S4: `test_capabilities_do_not_advertise_component_kinds_in_production`; new `test_capabilities_match_plan_for_every_component_kind` |
| Moving a row to a new version or digest | Q-929 (both founders) + proposal | S5a: new `test_state_row_holds_previous_version_and_digest`; S9: the tests named in section 8. S9 replaces the S4 tests that refuse an enable at another version or digest |
| Tenant scope, when a call may run | proposal | S5a: `test_state_row_keyed_by_tenant`, `test_other_tenant_row_invisible`; S6: new `test_call_refused_while_site_applying_after_enable_commit`, `test_call_refused_on_digest_mismatch`, `test_call_refused_when_user_disabled_during_lock_wait` |
| Caller's permissions | F2, card 11 (support refusal) + proposal (system and agent refusal) | S5b: `test_enable_runs_without_elevation`, `test_enable_refused_when_approver_lacks_settings_write`; new `test_enable_refused_for_support_system_and_agent`; S6: `test_handler_runs_as_caller_never_administrator`; S8: `test_native_caller_without_permission_denied_no_write` |
| Disable, compensation | F6 (no permission check) + proposal | S5b: `test_disable_leaves_native_records`, `test_pack_call_refused_after_disable`; new `test_compensated_enable_restores_previous_setting`, `test_compensation_mismatch_ends_recovery_required`, `test_undo_of_unchanged_enable_leaves_pack_on`, `test_undo_of_disable_by_support_ends_recovery_required`, `test_disable_waits_for_running_call`, `test_disable_needs_no_native_permission`, `test_enable_writes_row_identity_before_setting`, `test_undo_marks_compensate_last` |
| Operation identity | proposal | S6: `test_readback_applied_for_matching_record` (by operation row), `test_readback_pending_on_mismatch`, `test_same_key_second_call_no_second_effect`; new `test_native_write_and_operation_row_commit_together`, `test_late_commit_refused_after_key_closed`, `test_key_not_closed_before_deadline`, `test_closed_key_reads_not_applied`, `test_keys_differing_only_by_trailing_space_are_distinct` (again on the bench, S8) |
| Refusals reach the caller | proposal | S6: new `test_trading_refusal_recorded_failed_and_not_retryable`, `test_refusal_without_rollback_proof_stays_unknown` |
| Conflict | F4 (`create_*`) + proposal (`set_*`) | S1 (merged): `test_item_price_rate_conflict_refused_no_write` and the other S1 tests; new `test_set_call_refused_on_stale_revision` |
| Hidden duplicates | F5 + proposal | new `test_volume_discount_refused_when_rules_not_all_visible` (user permission on Company, on Item, owner-only, shared-only, unreadable); S8: `test_native_item_price_hidden_duplicate_blocked_by_native_check` |
| Concurrency | proposal | S8: `test_native_concurrent_volume_discounts_outcome_recorded`, changed to require one rule and one refusal; the list of other writers (section 8) is a recorded check, not a test |
| Recovery | ADR-0028 + proposal | S7: the `test_enable_crash_*`, `test_disable_crash_*` and `test_call_*` cases, one per table line, with two changed: a worker death at any point in an apply ends `recovery_required`, and the same key on a pack call is refused, not answered from store; new `test_enable_crash_during_compensation`, `test_enable_crash_after_compensation`, `test_enable_part_way_commit_ends_recovery_required` |
| Message log | Eldon, #827 | new `test_native_message_log_empty_after_call`, for success and each refusal (S6, S8) |
| Production last | proposal | `test_production_registry_accepts_trading_only`, moved to the change that adds the entry |

## Eldon's half (named, not decided here)
- Contract wording: what `component.*` does, the caller rule for enable (4.2), any id list in capabilities, and the code and field for a `TRD-*` refusal.
- A compiler rule that keeps the pack out of an initial build (section 1).
- The lock, or the pack calls, for his planned `price_list.update` and `customer.update` tools.
- Action-policy rows (SEC-019) for price list, item price, volume discount, credit limit, commission rate and sales team. ADR-0027 makes "setting or changing a limit" a human floor action. That sentence is about limits on agent autonomy; applying it to a customer's credit limit is our reading (the pack README reads it the same way), so his row must settle it.
- The fixture move from `sales.price_list` to the trading pack, and whether the old id stays beside it. That fixture is an initial build, so the pack must come in a later artifact there too (section 1). His row, or ours with `Cross-lane: approved by eldon`.

## Alternatives rejected
- Elevated write for enable, like other structural steps: against F2 and the pack's own rule.
- A custom field on native records for the operation id: changes built-in records, and a repeat that returns an existing record has nowhere to store the second request.
- Updating on conflict in a `create_*` call: against F4.
- A reader that looks up the admission time and closes keys itself: two places would apply one deadline.
- Restoring the pack for support when a disable is undone: would let support switch it on.
- Restoring manual rate editing on every disable: would quietly loosen a price control.

## Consequences
- S2b and S4 to S8 can be built from these rules. S9 comes before the first change of the registry's version, digest or level. S5a also adds the operation table; S6 needs no third journal.
- The row stays one row. Proposal for `docs/PLAN.md`, in a later change: add ERP-029 to Depends (same owner). ERP-028 can close with the in-memory anchor, because SEC-008 is Eldon's row in the same gate (ADR-0025); live calls still wait for the real one.
- Pack calls for one tenant queue behind each other. These are rare setup actions, so this is acceptable.
- Someone with direct write access to the tenant database could forge an activation or operation row. This ADR does not change that limit.
- **UNVERIFIED until S8:** that no native hook on these records commits part-way; that saving Selling Settings has no unwanted side effect; that the row-limit test sees every kind of limit; Item Price duplicate behaviour. Read only in an engine copy at 15.131.0, not the pinned 15.126.0: the engine refuses table changes after a write in the same transaction, and adds user, owner, share and hook limits in one place (`frappe/model/db_query.py`, `build_match_conditions`).

## Supersedes
None. Applies ADR-0028 and ADR-0027 to components.
