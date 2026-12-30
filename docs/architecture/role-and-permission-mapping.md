# Role and permission mapping

Status: draft
Owner: partner
Approved by: pending (with [ADR-0039](../decisions/ADR-0039-role-and-permission-mapping.md))

Plan ID: ERP-008. Detail for ADR-0039. Built so far, in narrowed form under ADR-0051 (SEC-022, BPL-032, BPL-068): managed roles, the action table, field levels for hidden fields (read-only fields wait for BPL-089) and `own_records`; record scopes, drift, the fence and agent principals are not built. A sentence in the present tense states a requirement; something is built only where the text says "built" or "on main". Main is still wider than ADR-0039 on export and on the rules of built-in roles (ADR-0039 item 24). This is internal documentation and may name the engine (ADR-0016). Engine behaviour is UNVERIFIED until the bench tests named here pass on the pinned version set (ERP-001, ERP-024). Engine concepts: https://docs.frappe.io/framework/user/en/basics/users-and-permissions and https://docs.frappe.io/erpnext/perm-levels, accessed 2026-11-18.

## 1. Inputs and outputs
| Input | Source | Trust |
|---|---|---|
| Roles, entities, fields, locations, workflows | Applied Blueprint revision, via the compiled artifact (contract section 9) | Verified by hash and schema; values are data, never code (T24, T26) |
| Entity, field, location and transition names in the engine | Engine mapping (contracts/engine-mapping.md, `roleMapping` and entity maps) plus entity reviewed mapping of engine draft capability and Blueprint `workflows[].transitions[].kind` (ADR-0037) | Reviewed, versioned |
| Who holds which role | Single authoritative assignment store **outside the engine site**: the regional role-assignment store of Accepted [ADR-0060](../decisions/ADR-0060-role-assignments-in-regional-store.md), which superseded [ADR-0007](../decisions/ADR-0007-identity.md) item 9 (Q-292 resolved); its design is [ADR-0087](../decisions/ADR-0087-regional-role-assignment-store-design.md) (SEC-024, Proposed), which wins where it differs (ADR-0039 item 11). Delivered by `sync_members` (follow-up `sync_principals` / extended `sync_members` contract ADR for agents & support) | Authenticated service channel only |
| Baseline grants | Engine mapping (D-5; the partner's answer of 2026-12-28; Eldon has not answered it, ADR-0039 item 24); validated strictly read-only, non-C3/C4, never `All`/`Guest`; for a scoped role never on a location type, a Blueprint entity withheld from it, or a type with a place link (a Link field to a location type, or a Dynamic Link that can name a location record) on itself or its lines (ADR-0039 item 4, place names) | Reviewed, versioned, structurally linted |

| Output (per site, all adapter-managed) | Engine object |
|---|---|
| Managed role per Blueprint role and per agent/support grant | Role, flagged managed in the adapter's own registry (`role.upsert` reuses disabled managed role on restore) |
| Permission rules | Custom permission rules per (managed role, document type, level) |
| Field levels | Field permission level property per mapped field (and `read_only=1` at level 0 for uniformly read-only/computed fields) |
| Workflow transition rights | Allowed role on each mapped transition |
| Record scope | User permission rows per shadow/agent user, limited to the document type of each class 1 entity of the scoped role, written before the rights (ADR-0039 items 4 and 14) |
| Assignments | Managed roles on each shadow, agent and support user, set only by `sync_members` / `sync_principals` |

## 2. Action table
| Blueprint action | Engine rule flags | Condition |
|---|---|---|
| read | read | always |
| read | report, print | Only after `DENY-21`, `DENY-22` and `DENY-23` pass on the bench. Off until then |
| create | create | needs read on the same entity in the Blueprint, else the plan rejects; masked-entity create gated on `DENY-23` and `DENY-38` |
| update | write | needs read; masked-entity write gated on `DENY-23` and `DENY-38`; for agents, restricted to `docstatus == 0` drafts on entities whose reviewed mapping of engine draft capability and Blueprint `workflows[].transitions[].kind` (ADR-0037) permits drafts, and stripped on non-submittable master/settings entities (`DENY-36`) |
| delete | delete | needs read; never for agent roles |
| submit | submit | needs read; never for agent roles |
| cancel | cancel | needs read; never for agent roles |
| create and cancel | amend | both present; never for agent roles (`DENY-40`) |
| export | export | needs read; never for agent roles; withheld on an entity with hidden or read-only fields or any scope other than `company` until `DENY-22` and `DENY-64` pass (ADR-0039 item 23; main still gives it, ADR-0039 item 24) |
| approve | no document flag; allowed role on the workflow transitions the Blueprint approval rule names | never for agent roles |
| (none) | share, import, set user permissions, email | never granted |

| Blueprint scope | Engine mechanism |
|---|---|
| company | none |
| branch, warehouse, department | User permission per holder on the mapped location record, limited to the document type of each class 1 entity; rows before rights (ADR-0039 item 14). Every record read or written follows the place rule of ADR-0039 item 4 (every place link of any kind, Link or Dynamic Link, on the record and its lines, inside the limit; a write judged on the stored record and on the record as it would be stored, refused by the place guard on the server otherwise; `item` excepted for reading only, with every place link on it hidden; `DENY-60`, `DENY-61`, `DENY-65`). Each granted entity is in one class of ADR-0039 item 4, class 2 first: (1) the place rule enforced on every read route and every write; for reading with the engine alone, a Link field to the location type on the document itself, every one checked by the engine, no other place link of any kind on it and none on any child table, never a Single type; for writing never the engine alone, always the place guard (`DENY-65`); (2) only `item`, read only, the server returning only the reviewed list of ADR-0039 item 4 class 2, everything else hidden (withheld with today's code; `DENY-62`); (3) anything else: withheld, reason shown at plan, not built yet; among them every type with a Dynamic Link that can name a place, on the document or its lines, and every type whose writes the place guard does not check yet (interim rule, ADR-0039 item 4 class 3; `RM-019`, `DENY-35`) |
| own_records | Owner-only flag (`if_owner`) on the role's rules |
| assigned_records | none built: plan rejects with `unsupported_value_type` and a clear reason (D-3) |
| Multiple roles with differing scopes on a shared entity | Forbidden (fails open under engine OR union semantics): rejected at assignment store & `sync_members` (`scope_conflict`; `DENY-34`); not built on main |

| Blueprint flag | Engine effect |
|---|---|
| isAdmin | none (platform right only, `DENY-41`) |
| canUseChatActions | none (gateway only, `DENY-41`) |

## 3. Permission levels
For entity E with mapped fields F and roles R that have read on E:
1. For each field f, the signature is `sig(f)` = the sorted list of `(role, mode)` with mode `w` (writable), `r` (read-only) or `h` (hidden). A role's mode comes from its `hiddenFields` and `readOnlyFields`. It is `r` if the role lacks update, and `r` for all roles if the field is Blueprint `readOnly` or computed (which is marked `read_only=1` on the DocField).
2. A field whose signature is uniform across all read-capable roles—every role `w`, or `r` where the role lacks `update`, or `r` for all roles because the field is `readOnly` or computed—stays at level 0 so uniformly read-only/computed fields do not consume permlevels 1 to 9.
3. Other signatures keep the level they had in the previous layout. New signatures take the lowest free level, 1 to 9. A level whose signature disappears is freed only after its fields have moved.
4. For each role and level: read if the mode is not `h` for those fields; write if the mode is `w`.
5. If more than 9 signatures are needed, the plan rejects with `limit_exceeded` (`limit: permission_levels`).
6. For `item` read by a branch, warehouse or department role (class 2), F is every field the site has on the type, mapped or not, and every field off the shown list of ADR-0039 item 4 class 2 is `h` for that role; a field that cannot be placed so withholds `item` (`DENY-62`). Levels are the second check only: a field added outside an apply arrives at level 0, so the server returns, filters and sorts `item` for that role by the shown list alone (ADR-0039 item 4 class 2; not built, and `item` is withheld until it is).
7. Child-table fields follow the same rule on the child type. Whether the engine applies child-field levels across parent forms, REST `insert`/`PUT`, mandatory (`reqd`) hidden fields, and reports is UNVERIFIED until `DENY-23` and `DENY-38` pass on the bench (gating `RM-018`).

The layout is a pure function of (previous layout, target roles, target fields). Same inputs, same bytes (contract principle 4).

## 4. Drift fingerprint
`sha256` over canonical JSON (sorted keys, sorted arrays) of:
- all managed roles and their rules;
- all custom permission rules on mapped document types, plus all permissions held by built-in/automatic roles (`All`, `Guest`, `Desk User`, `Website Manager`) across mapped AND unmapped business, audit, system, file and ledger types (`Version`, `Comment`, `Communication`, `Activity Log`, `Notification Log`, `File`, `ToDo`, `User`, `Prepared Report`, `Data Import`, `GL Entry`, `Stock Ledger Entry`) outside an explicit reviewed allowlist;
- the level of every mapped field, and of every field the site has on `item` while a branch, warehouse or department role reads it;
- transition allowed roles on mapped workflows;
- the complete user inventory, enabled flags and **every** role on every user (shadow, agent, support, unmanaged, including disabled users) (managed AND built-in/automatic), plus user permission rows;
- reviewed baseline grants (structurally checked: read-only only, no C3/C4 fields, never `All`/`Guest`);
- strict user permissions, and every Link field to a location type, with its ignore flag, and every Dynamic Link field, on mapped document types and their child tables (ADR-0039 items 4 and 14).

The expected value is computed from the applied Blueprint, the mapping, the baseline grants and the external assignment store at `syncVersion`. It is compared:
- as a post-condition of every `sync_members` and of every role-touching `apply` (which clears affected user caches, invokes `sync_members` with a new store-issued monotonic `syncVersion`, and checks the full fingerprint before reporting `applied`);
- on a schedule (D-1);
- on demand from the team console.

On mismatch the adapter records the diff internally, alerts, strips any non-managed roles from engine users / disables unmanaged enabled users / removes extra grants first (a holder's scoped rights before any of its rows, ADR-0039 item 14), then restores missing approved rules from the Blueprint layout, then re-checks. Restoring an already-approved Blueprint layout is reconciliation rather than a new permission grant under [ADR-0027](../decisions/ADR-0027-human-floor-action-policy-and-agent-authority.md) only once Eldon confirms that reading in writing; until then a restore that adds access needs human approval (ADR-0039 item 19). A second consecutive mismatch marks the site `recovery_required`.

## 5. Fail-closed requirements
| ID | Requirement |
|---|---|
| RM-001 | No role, scope, user or tenant is read from `input`, the artifact, a model output or an event; only `sync_members` (or follow-up `sync_principals`) sets assignments from the external assignment store (CE-SEC-001) |
| RM-002 | Any failed lookup (assignment store, mapping, engine read, cache) denies; no default role, no stale cache past D-2, no fallback to System Manager, Administrator or any built-in role (CE-SEC-002) |
| RM-003 | Unmapped entity, field, action, location or scope rejects the role step at plan |
| RM-004 | No built-in engine role is ever granted or assigned by the adapter; the adapter changes a built-in role's rules only to remove access (ADR-0039 items 1 and 15; on main built-in roles still keep their copied standard rules, ADR-0039 item 24) |
| RM-005 | Automatic/built-in engine roles (`All`, `Guest`, `Desk User`, `Website Manager`) hold zero permissions on mapped types AND on unmapped business/audit/system/file/ledger DocTypes outside an explicit reviewed minimal allowlist; checked before `ready` and in every drift check |
| RM-006 | Unknown role in an assignment: `unknown_role`, no member changes (contract 5.9) |
| RM-007 | A member with no active role has a disabled shadow user |
| RM-008 | A disabled Blueprint role has no rules and no holders, and its record is kept (`role.upsert` reuses it on re-enable) |
| RM-009 | Removing a role that is still assigned is refused (`subject_in_use`) |
| RM-010 | The engine permission cache is cleared for affected users before the apply reports success, and after record-scope rows or the removal of rights commit, before the next step (ADR-0039 item 14) |
| RM-011 | Drift strips non-managed roles/unmanaged enabled users and removes extra grants (scoped rights before rows) before restoring approved layout; repeated drift sets `recovery_required` |
| RM-012 | `recovery_required` makes the gateway refuse tenant calls except platform status reads |
| RM-013 | Agent engine users have no password, API key or email, cannot sign in, carry one managed role per grant, receive `create`/`write` only on `docstatus == 0` drafts of draft-capable entities (non-submittable master/settings create and write stripped), are denied at the gateway and the adapter from the moment a revoke, expiry or kill commits, which then reports complete without waiting for the engine (`ALP-022`, `ALP-036`, ADR-0039 item 22), have their engine user's disable started at once and reported done only when the engine's own read shows it disabled (a failed disable is drift, and the tenant is fenced if the access cannot be removed), fail closed when kill flag is unreachable (`ALP-036`), and use principal-kind-bound `S09` credentials |
| RM-014 | No agent call runs as a human shadow user; engine bounds the grant only while the gateway enforces on-behalf-of intersection (residual risk documented) |
| RM-015 | Multiple roles on one member with different scopes on a shared entity (`own_records` + `branch`, `branch-A` + `branch-B`) are forbidden and rejected at assignment store & `sync_members` (`scope_conflict`) |
| RM-016 | `isAdmin` produces no engine permission |
| RM-017 | Share, import, set user permissions and email are never granted |
| RM-018 | Report, print, and masked-entity `create`/`write` stay gated until `DENY-21`, `DENY-22`, `DENY-23`, and `DENY-38` pass on the bench; export on a masked or scoped entity stays off until `DENY-22` and `DENY-64` pass; a hidden field is never a filter, sort or group-by (`DENY-63`) (ADR-0039 item 23) |
| RM-019 | A role with `branch`, `warehouse` or `department` scope gets no rule, no transition right and no field level on a granted entity that is neither class 1 nor class 2 of ADR-0039 item 4 (`item` is class 2 whatever links it has, once every field on its hidden list can be hidden and the gates in ADR-0039 item 14 pass; with today's code it is withheld); the plan names the entity, the location type and the reason, and the role's other grants stay (interim rule, ADR-0039 item 4 class 3; `DENY-35`) |
| RM-020 | A role-touching `apply` never reports `applied` until permission cache clear, full `sync_members` at a newly allocated store-issued `syncVersion`, and full drift fingerprint post-condition succeed; failure compensates or enters `recovery_required` (`DENY-43`) |
| RM-021 | Baseline reference-data grants must pass structural validation: `read`-only, no C3/C4 fields, never `All`/`Guest`; for a branch, warehouse or department role never on a location type, a Blueprint entity ADR-0039 item 4 withholds from it, or a type with a place link (a Link field to a location type, or a Dynamic Link that can name a location record) on itself or its lines (`DENY-45`) |
| RM-023 | A holder has a live rule on a class 1 entity only while its committed rows for that type are exactly the snapshot's set, read back; rights off first (committed, caches cleared, gone in the engine's lookup), rows next, rights back last; role steps and syncs of one site run one at a time; rows are added, removed or changed only after the fence has blocked new calls and every other call and job on the site that started before the caches are cleared again has ended, whoever runs it; if that cannot be confirmed, rows stay as they were, rights stay off and the step fails (neither the fence nor the wait is built, and it is not shown yet that the engine lets the adapter confirm the wait; until both are built, scoped roles keep no rules) (ADR-0039 item 14, `DENY-58`) |
| RM-022 | Gateway error mapping (`PLT-024`) strips managed engine role names so engine identifiers never surface to callers (`ADR-0016`, `DENY-46`) |
| RM-024 | A holder limited to a branch, warehouse or department may not create, save, submit, change, cancel, amend or delete a record unless it passes the place rule both as stored before and as it would be stored after the write (engine-filled and copied values included, same transaction; a create has only the after state, a delete only the stored one), and every record it names passes the place rule too (a place inside the limit, `item` in a line, a record of a type that is no Blueprint entity and has no place link on itself or its lines, and only the closed list `Company`, `Item Group`, `Brand` of ADR-0039 item 4 may be named, the link only; a record of an entity withheld from the role only once that entity is class 1 for it and the record passes); may not rename or merge at all; the place guard inside the site refuses it on the server for every route and job, with the answer for a missing record and no change; not built on main (ADR-0039 item 4, `DENY-65`) |

## 6. Denied-case tests the implementation must ship
Each runs against the fake adapter and the real adapter on a bench. DENY-49 to DENY-57 were used by the closed #450 draft and are not reused. "Denied" means: no effect, an audit record and the contract's refusal event. Probes use the harness `action_probe` and an extended probe per entity, action and field (the harness extension needs a contract ADR, Eldon's lane).

| ID | Case | Expected |
|---|---|---|
| DENY-01 | `sync_members` input carries an extra `roles`, `isAdmin`, or `canUseChatActions` key | `invalid_request`, no change |
| DENY-02 | Artifact or `input` names a user or role to assign | Rejected; assignments unchanged |
| DENY-03 | `onBehalfOf.roleIds` lists the owner role for a sales user's call | Result identical to without it (ADP-C-012) |
| DENY-04 | Assignment store unreachable during sync | Sync fails; no shadow user gains a role |
| DENY-05 | Engine role read raises an error during a permission check | Denied; never System Manager or Administrator |
| DENY-06 | Mapping lacks an entity a role grants | Plan rejects the role step |
| DENY-07 | Mapping lacks a field in `hiddenFields` | Plan rejects; no rule written |
| DENY-08 | Blueprint action not in the action table (future enum value) | Plan rejects |
| DENY-09 | Role with `assigned_records` scope | Plan rejects (`unsupported_value_type`) |
| DENY-10 | Branch scope naming a location that is not applied | Plan rejects (`subject_missing`) |
| DENY-11 | Unknown role id in `sync_members` | `unknown_role`; no member changed |
| DENY-12 | Member with zero roles | Shadow user disabled; action probe denied |
| DENY-13 | Shadow user holding no managed role reads each mapped type | Denied for all (automatic roles carry nothing) |
| DENY-14 | Sales role with `credit_limit` hidden reads a customer via form, list, report and API | Field absent everywhere |
| DENY-15 | Role with `readOnlyFields` writes that field | Denied; value unchanged |
| DENY-16 | Branch-A user reads, lists and links a branch-B record of a class 1 type (ADR-0039 item 4; a line link makes a type class 3, bench `test_03`; mixed places are DENY-60) | Not found / denied |
| DENY-17 | own_records user reads another user's record | Denied |
| DENY-18 | Role with read only tries create, write, delete, submit, cancel, export | Each denied |
| DENY-19 | Role without approve fires the approval transition | Denied |
| DENY-20 | Any managed role tries share, import, set user permissions, email | Denied |
| DENY-21 | Hidden field via print and print preview | Absent (gates RM-018) |
| DENY-22 | Out-of-scope record via report view and export | Absent (gates RM-018) |
| DENY-23 | Hidden child-table field via parent form, report and API | Absent (gates RM-018 alongside DENY-21 and DENY-22); read side covered on a real bench by `apps/engine/change_engine/change_engine/tests/test_bpl_068_real_bench.py` |
| DENY-24 | Ten distinct role-varying field signatures on one entity (uniform `readOnly`/computed fields excluded at level 0) | Plan rejects (`limit_exceeded`) |
| DENY-25 | Remove a role still assigned | `subject_in_use`; nothing changes |
| DENY-26 | Narrow a role while a user's session is cached | Next call denied (cache cleared, RM-010) |
| DENY-27 | Staff adds a rule to a managed role directly in the engine | Drift detected; extra rule removed; alert |
| DENY-28 | Staff grants System Manager to a shadow user directly | Drift detected; non-managed role stripped first; alert |
| DENY-29 | Fault during role reconciliation | Compensated to before-layout; fingerprint equals pre-apply |
| DENY-30 | Fault during that compensation | `recovery_required`; gateway refuses tenant calls |
| DENY-31 | Agent user signs in, uses an API key or receives email | Not possible |
| DENY-32 | Agent grant includes submit or approve | Stripped; agent submit and approve denied |
| DENY-33 | Agent call attempts to run as its owner's shadow user or use human-bound `S09` credential | Refused by the adapter |
| DENY-34 | Member assigned conflicting scopes on a shared entity (`own_records` + `branch`, or `branch-A` + `branch-B`); vs non-conflicting roles on disjoint entities (branch-A sales + company-wide read-only on separate DocType) | Shared-entity mixed scope rejected (`scope_conflict`); disjoint scopes enforced per entity without widening |
| DENY-35 | Scoped role grants an entity with no place field (`customer`), one with a place link on its lines (Sales Order for a warehouse scope), one with an unchecked place field on the document, one with a Link field to another kind of place (a Warehouse link on a type a branch scope grants) and one with a Dynamic Link that can name a location record, next to a class 1 one and `item` | No rule, transition right or field level on the first five, reason shown at plan; the class 1 entity is scoped; `item` is read only once every field on its hidden list can be hidden and the gates in ADR-0039 item 14 pass (DENY-39 among them, which needs a class 1 type first), and withheld with a reason before that, so with today's code the role gets nothing at all (`RM-019`; interim rule, ADR-0039 item 4 class 3) |
| DENY-36 | Agent attempts direct `create` or `write` on non-submittable master or settings entity (Supplier bank details, Customer, Item, price list) | Denied (only `docstatus == 0` drafts on draft-capable entities allowed) |
| DENY-37 | Normal shadow user or automatic role probes unmapped audit/system/file/ledger DocTypes (`Version`, `Comment`, `File`, `Communication`, `Prepared Report`, `User`, `GL Entry`) | Denied; automatic permissions stripped before `ready` and by drift (`RM-005`) |
| DENY-38 | Caller injects `hiddenFields` or `readOnlyFields` (including child-table fields and `reqd` hidden fields) via `insert` or REST `PUT` | Rejected or stripped; field unaltered on stored record (gates RM-018) |
| DENY-39 | `branch-A` user invokes autocomplete (`search_link` / `validate_link`) targeting a `branch-B` record of a linked type (`Employee`), and `Customer` (class 3) | Out-of-scope records absent and no customer at all (interim rule, ADR-0039 item 4 class 3); existence not leaked. Judged on the site with our route guard on, over the real HTTP route with a valid internal token: the routes ADR-0039 item 14 names get 404. Run with the holder's rows written as the adapter writes them; allowed control: over `GET /api/resource/<type>` with the same token the holder gets its own in-scope record of a class 1 type among the guard's four read types and not the out-of-scope one, and the test fails if no place rows are written; not passed while there is no such type. Not judged on the raw engine (bench `test_09`, `test_11`) |
| DENY-40 | Role has `create` without `cancel` (tries `amend`), or has `amend` flags without `update`/`submit` | Amend refused unless both `create` and `cancel`; absent update/submit still denied |
| DENY-41 | Member with `isAdmin: true` and minimal Blueprint role tries admin/system actions in engine | Zero extra engine rights granted (`RM-016`) |
| DENY-42 | Revoked, expired, or killed agent calls adapter, or kill-flag store unreachable during agent call; and the same with the engine user's disable made to fail | Denied at the gateway and the adapter from the commit, which reports complete without waiting for the engine; the engine user's disable starts at once and is reported done only when the engine's own read shows it; with the disable failing the agent stays denied, drift is raised and the tenant is fenced if the access cannot be removed; adapter fails closed (`ALP-022`, `ALP-036`, ADR-0039 item 22) |
| DENY-43 | Fault in `sync_members` immediately after a role-touching `apply` narrows role scope | `apply` compensates back to pre-apply layout (or `recovery_required`); never reports `applied` (`RM-020`) |
| DENY-44 | Unmanaged enabled engine user created directly in site, or extra built-in role attached | Caught by drift fingerprint; unmanaged user disabled and role stripped first (`RM-011`) |
| DENY-45 | Baseline grant proposal with `write`/`create`/`export`, C3/C4 field, or `All`/`Guest` role; for a scoped role, a baseline grant on a location type, on `customer` (withheld, class 3), on a reference type with a Link field to a location type, or on one with a Dynamic Link that can name a location record | Rejected by structural lint/validation (`RM-021`) |
| DENY-47 | Agent attempts create or write on submitted/cancelled document, or create Supplier, Item or price list directly | Denied; no live master or document mutation; pending-change draft only |
| DENY-48 | Member with canUseChatActions false invokes a chat action; repeat human-scope/agent-grant TC-13 mismatch | Gateway refuses; engine alone bounds agent grant only, residual dependency recorded |
| DENY-46 | Engine permission error mentioning a managed engine role name passes through gateway (`PLT-024`) | Managed role name stripped from customer-visible error (`RM-022`, `ADR-0016`) |
| DENY-58 | Rows before rights, with a fault injected between each pair of steps: first grant; one more class 1 entity granted to a live role; a holder's place changed; a place and an entity taken away; a holder's row for one granted type deleted outside a sync; a list call and a background job as the holder, held after their rights are read, across the step that takes rights off and changes rows, and one that never ends; a call that started before a first grant's rows were added and refills the cache after the clear, before the rule goes on; another user's call that started before, reads the holder's rows (none on a first grant) and is held before it writes them to the shared cache under the holder's name, and one such call that never ends; a strict setting, ignore flag, new Link to any location type or new Dynamic Link that can name a location record changed on a live class 1 type inside and outside an apply. Probe as the holder after each step | Never more than the before or the after scope at any step; rows do not change while a held call by anyone runs and stay unchanged, with rights off and the step failed, if it never ends; never more than the after scope once the rule goes on; inside an apply the rule is off and the wait finished before the change. The row deleted outside a sync and a change outside an apply are the window ADR-0039 item 14 names: found at the next drift check and repaired by taking the rights off (`RM-023`) |
| DENY-59 | `warehouse-A` user lists, reads and searches Warehouse with no reference type, another type and its own type | No place outside its scope appears; while ADR-0039 item 4 withholds place names, none at all |
| DENY-60 | Mixed places (the place rule, ADR-0039 item 4). `branch-A` user: a record whose header names branch A and a warehouse of branch B; one whose header names branch A and one line a warehouse of branch B; one with a warehouse whose parent the site cannot tell; one whose Dynamic Link names a warehouse of branch B. `warehouse-A` user: a record naming warehouse A and a branch other than the one above warehouse A; one whose line names warehouse B. Each by single read, list, report view, REST, search and link | Not found, the same answer as a missing record, on every route; none appears in a list or count |
| DENY-61 | Empty places: a record whose Link field of the scope's kind is empty, in the list and the single read; a role whose scope has no values; a holder who would have no row for a class 1 entity the role grants | The record stays closed; the role is rejected at plan and at sync (ADR-0039 item 14) |
| DENY-62 | `warehouse-A` user reads `item` by form, list, REST, report view, search, and in the lines of a document made of the item | Only the shown list of ADR-0039 item 4 class 2 appears: no default warehouse or other item default, no reorder row, no supplier or customer table, no `valuation_rate`, `last_purchase_rate` or other number off that list, no link to another record, no file, no row; a field added to `item` outside an apply does not appear, before the next drift check too; with today's code `item` is withheld whole |
| DENY-63 | A role with a hidden field (`credit_limit` on customer; any field on `item`'s hidden list for a scoped role) filters, sorts or groups by that field, or asks for a count or sum by it, through list, report view, REST and `frappe.client.get_list` | Refused, or the same answer as for a field that does not exist; never a row set, count or order that depends on the hidden value |
| DENY-64 | Export on an entity with hidden or read-only fields, on an `own_records` entity and on a scoped entity | No export flag is written and export is refused until DENY-22 and this case pass on the bench; after that no hidden field and no record outside the scope or of another owner is in the file (ADR-0039 item 23; main gives export today, ADR-0039 item 24) |
| DENY-65 | Writes against the place rule. `branch-A` user (and `warehouse-A` user for the same cases with warehouses), each through form save, REST insert and `PUT`, method call, import, workflow transition and background job: create a record with a place of branch B in the header, in one line, and in a Dynamic Link; change an in-limit record so a header or line place moves outside (move out); change an out-of-limit record so its places come inside (pull in); add or change one line on an in-limit record so it names a warehouse of branch B; submit, cancel, amend, delete and fire a transition on a record it cannot open; rename any record, and rename one into an existing record (merge); create with an empty Link field of the scope's kind, or empty one on an existing record; save where an engine default, or a default copied from a named `Item Group`, `Brand` or `Company`, fills in a place outside the limit; name in any field a business record that lies outside the limit (a sales order of branch B); name a setup record of a type not on the closed list of ADR-0039 item 4 whose place links point outside the limit; name a customer or a price list (withheld, class 3) | Refused on the server (the place guard, or the engine's own check turned into the same answer), with the answer for a missing record, naming no field or place; stored header and lines unchanged, no new record, no amended copy (ADR-0039 item 4, `RM-024`) |

Allowed-case controls (so denies are not vacuous): the owner role can do every action the Blueprint lists; a sales role can create an order in its branch (a branch-scoped one only once the customer's branch field of Q-995 on PR #1011, a mapped branch field on the order and a place rule for the price list exist; none is agreed for the price list yet); an accountant sees `credit_limit` and can filter, sort and export by it on an unmasked company-scope grant (DENY-63, DENY-64); a `branch-A` user reads and lists a record whose every place link lies at or under branch A, and a `warehouse-A` user one that names warehouse A and the branch above it (DENY-60, DENY-61; each fails if no place rows are written); a `warehouse-A` user sees an item's name and the fields of the shown list (DENY-62); a `branch-A` user with create, update, submit and cancel creates, changes, submits and cancels a record whose every place link, header and lines, lies at or under branch A (every warehouse on the order and its lines set inside the limit), naming a company, an item group and a brand whose default warehouses lie in branch B or are empty, and every other record named is of a type that is no Blueprint entity and has no place link, or is of a class 1 entity and lies inside the limit (this control cannot pass today: a sales order must name a customer and a price list, and the texts record a branch field for the customer only (ADR-0153 question 4, Q-995), none for the price list, which ADR-0153 question 1 only recommends opening whole and Q-992 leaves open for both founders; so DENY-65's allowed control stays unrunnable until a price-list rule is agreed, or the control is moved to a write that names neither), and the write succeeds (DENY-65; fails if no place rows are written).

## 7. Decisions needed
1. **D-1** Drift check schedule: hourly per site plus every apply and sync (partner, 2026-12-28 on #950; Eldon has not answered it, ADR-0039 item 24).
2. **D-2** Maximum age of any cached role or permission set: 0 (ADR-0060 item 10, ADR-0039 item 24); the engine's cache is cleared on change.
3. **D-3** Whether `assigned_records` gets an engine mechanism (a reviewed permission-query component) or stays gateway-only. Partner, 2026-12-28 on #950: refused at plan with a clear reason until built, no mechanism now; Eldon has not answered it (ADR-0039 item 24).
4. **D-4** *(Resolved)* Forbid one member from holding multiple roles with differing scopes on any shared entity; to be enforced at the assignment store and `sync_members` (not built on main, ADR-0039 item 4).
5. **D-5** Whether reference-data baseline grants live in component manifests (contracts lane) or in the engine mapping (both subject to `RM-021`). Partner, 2026-12-28 on #950: the engine mapping; Eldon has not answered it (ADR-0039 item 24).

## 8. Open questions
1. *(Resolved for Eldon's review)* `agent-least-privilege.md` §3.1, `ALP-001`, and `OQ-2` were updated by PR #129 (confirmed in ADR-0060 item 4) to state that an agent never uses a human shadow engine user and gets a separate draft-only agent engine user carrying one grant-intersected managed role per agent grant (`ADR-0039`).
2. Per-member scope values (a sales rep for branch A, another for branch B, same role) are not in Blueprint schema v0; today that needs two roles. A schema change is Eldon's lane.
3. Follow-up contract ADR (Eldon's lane): extend `sync_members` or add `sync_principals` to carry agent (`ag_*`) and JIT support (`PLT-019`) principals with grant-intersected capability sets and expiry (`S17`), plus `engine.permission_drift` on `contracts/events.md`.

Implementation gates: Q-292 is resolved and ADR-0060 is Accepted; code that reads or writes the store waits for ADR-0087 (SEC-024, Proposed), which wins where it differs (ADR-0039 item 11). Agent draft capability is reviewed mapping metadata, not a nonexistent manifest `transitionKind` field: ADR-0037 defines Blueprint transition `kind`, which alone does not establish a safe engine draft state. Missing capability proof denies agent writes. Hold a tenant reconciliation fence over apply, full sync and fingerprint verification, blocking tenant business calls; retain it on any failed or unverified compensation; before record-scope rows are added, removed or changed it also waits for calls and jobs already running (ADR-0039 item 14).
