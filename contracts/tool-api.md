# Tool API

Version: 0.10.2
Status: draft
Owner: eldon

Contract 3. The typed actions the chat (and scheduled agents) may call. Tools are **generated per tenant from the Blueprint** and component manifests; nobody hand-writes a tool for one client. The model chooses a tool and fills arguments; code executes it. Principle 6: numbers come from code, words come from the model.

## 1. Tool definition format
Each tool is a JSON object (shown as YAML here for readability). The generator emits JSON.

```yaml
name: sales_order.create          # <entity>.<verb>
version: 1                        # integer, bumps when input/output shape changes
kind: write                       # read | write | admin
labels: {ar: "...", en: "Create a sales order"}
description: "..."                # shown to the model; generated, localised
entity: sales_order
requires:
  permission: {entity: sales_order, action: create}
  scope: from_caller              # always evaluated for the caller, never widened
approval:
  required: false                 # true if an approval rule matches (see section 5)
  rule: null
idempotency: required             # required for write/admin tools
input_schema: {...}               # JSON Schema generated from entity fields
output_schema: {...}
limits: {rate_per_minute: 30, max_rows: 200, token_budget_class: small}
effects: {ledger: false, tax: false, external_send: false}
source: {blueprint_revision: 12, component: core.sales_order@0.1.3}
```

### 1.1 Generated fields (0.3.0)
The generator emits these fields in addition to the format above ([ADR-0037](../docs/decisions/ADR-0037-manifest-risk-class-and-transition-kind.md)). Clients that ignore them behave as before; the gateway and `check_tool_api` rely on them.

| Field | On | Meaning |
|---|---|---|
| `risk_class` | every tool | `R0` to `R4` from the action policy table (section 11). A `read` tool is always `R0`. |
| `agent_creatable` | every tool | Whether an agent (not a human) may propose this call. Always `false` for `R4`, for `approval.decide`, `blueprint.propose_change` and for approve and reject moves. On `transition` tools: true only if at least one transition is agent-creatable; a split R4 tool (section 3) is always `false`. |
| `entity_class` | entity tools | `plain`, `stock` or `ledger` (section 11); a manifest `tax` class shows as `ledger` plus `effects.tax`. |
| `requires.roles` | every tool | Sorted role ids that may call the tool (from the Blueprint permissions). |
| `requires.scopes_by_role` | every tool | The Blueprint scope of each of those roles; the gateway applies it per caller (section 4, step 4). |
| `requires_by_value` | `report.run`, `metric.query` | `{argument, roles: {value: [role ids]}}`: which roles may pass each enum value of `argument` (`report_id` or `metric`). The runtime shows a model only the values that one of the caller's roles may pass. |
| `field_access` | entity tools | `{hidden_by_role: {role: [field ids]}, read_only_by_role: {role: [field ids]}}`, from `hiddenFields`, `readOnlyFields` and `visibleToRoles`. Since 0.10.0 ([ADR-0153](../docs/decisions/ADR-0153-who-may-call-which-tool.md), Proposed) a rule on the entity of a child table's rows is listed on the parent's tools as `<relation>.<field>` (`lines.unit_price`). On `<entity>.get`, which decides what a person may not see, `hidden_by_role` lists the rules of every role of the Blueprint, also the `hiddenFields` of roles that may not read the entity and the rules of roles that the chat may not act for (`canUseChatActions: false`): a person who holds such a role beside one that gives the tool keeps the rule. Every `<entity>.get` also has `unread_by_role: {role: [entity ids]}`, `{}` when there is nothing to say: the entities without a `get` tool (rows, and records that no role reads for which the chat may act) of which the Blueprint hides a field from the role. A set with a `get` that lacks it is refused (`TAPI-SHAPE-004`): a missing key does not mean that there is nothing to say. Something is hidden from whoever holds that role, and a value made through a link to such an entity is hidden from everybody. A rule for a field the entity does not have gives no tool set (`TAPI-REF-001`). |
| `x-rows-of` in `output_schema` | entity tools with a child table | On the array of each child table (since 0.10.0, [ADR-0153](../docs/decisions/ADR-0153-who-may-call-which-tool.md), Proposed): the id of the entity its rows are made of. A field that one of the caller's roles hides on `<entity>.get`, or that `<entity>.get` leaves out for a narrower scope than the company, stays out of these rows too, whichever role gives the document. Rows of an entity without tools of its own that link to a record (`sales_order_line` to `item`) keep out in the same way each field that has the name of one hidden on that record, on its rows, or on a record it leads to by links in any number of steps; this needs a record that has a `get` tool, and a record without one is not followed. Else they have only the rules in the document's `field_access`. The `rows` of a `list` answer are the records themselves and carry none. A table without it is refused (`TAPI-SHAPE-005`). |
| `x-made-of` in `output_schema` | entity tools | On every field of a record and of its rows, except the tables themselves (since 0.10.0, [ADR-0153](../docs/decisions/ADR-0153-who-may-call-which-tool.md), Proposed): what the value is made of, sorted. `[]`: a person types it or the platform sets it (`id`, `version`, `state`). Names: fields beside it, from `computed.inputs` of the Blueprint; a link stands for the linked record; on a record with rows its tables are always among them, because `inputs` cannot name them. `*`: code makes the value and the Blueprint does not say of what (`readOnly` without `computed`, no inputs, a number whose inputs are only texts, or a value that leads back to itself; a set with such a ring and no `*` is refused). A value made of something hidden from the caller, in any number of steps over fields, rows and links, is hidden like a field with a rule of its own; `*` is hidden from everybody from whom the plan hides anything (the three numbers of the item in ADR-0153 item 11 excepted). The same holds, whatever the names say, for every value but a date or a time that is made of a link, or of rows that do not state their own price, and for money that names no money and no such rows; these and each number with `*` are hidden too when only something of an item is left out for a narrower scope. Rows state their price with money that code makes, in any number of steps, of a price and a quantity that a person types in the row, by exactly these names: `price`, `unit_price`, `cost`, `unit_cost`, `rate` or `unit_rate`, and `quantity` or `qty`. Rows of texts, choices, dates and yes or no alone are not asked. A field without it counts as `*`, and a set whose `get` tools lack it is refused (`TAPI-SHAPE-005`). |
| `approval.rules`, `approval.conditional`, `approval.approver_roles`, `approval.self_approval`, `approval.agent_required` | tools with `approval` | All matching rule ids, whether any has conditions, the approver roles of their steps, whether self-approval is allowed, and whether an agent caller always needs human approval. `approval.rule` stays the first rule id. `approval.per_transition` is `true` on `transition` tools: the per-transition `approval` decides. |
| `transitions[]` | `<entity>.transition`, `<entity>.transition_<id>` | One entry per Blueprint transition in that tool: `id`, `from`, `to`, `kind` (`advance`, `approve`, `reject`, `cancel`, `reversal`, `cancel_draft`), `labels`, `risk_class`, `agent_creatable`, `allowed_roles`, `approval`, `guards`, and the inputs the checker recomputes from: `from_state_kind`, `to_state_kind`, `approval_step`, `declared_kind` (the Blueprint `transitions[].kind` or null). The tool's `risk_class` is the riskiest transition. The `transition_id` enum lists exactly these ids. |

### 1.2 Definition set
The stored set is `{toolApiVersion, blueprintRevision, registry, manifests, contentHash, tools}`. `toolApiVersion` is the set format, `0.3.0` since `field_access` names the fields of rows and `x-rows-of` what they are made of, and `x-made-of` says it for each field; a set in an older format is refused (`TAPI-SHAPE-003`). `registry` is `{source, sha256}` of the L0 registry or null; `manifests` is `{components: ["id@version"], sha256}` of the manifest risk-class declarations used, or null. The checker needs the same registry and manifests to recheck a set (`TAPI-REGISTRY-003`, `TAPI-MANIFEST-003`).

## 2. Naming
- Pattern `^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$`: `<entity or domain>.<verb>`, matched in full (a trailing newline is refused), at most 64 characters (since 0.5.0, ADR-0128). Names are unique after trimming and lower-casing (`TAPI-NAME-001`); the generator refuses a Blueprint whose tool name would be longer (`TAPI-NAME-004`).
- Standard verbs: `get`, `list`, `search`, `create`, `update`, `submit`, `cancel`, `transition` (workflow move; argument `transition_id`), `approve`, `reject`, `export`, `report.run`, `metric.query`.
- Platform tools (not entity-bound): `blueprint.propose_change`, `blueprint.explain_diff`, `approval.list_mine`, `approval.decide`, `report.run`, `metric.query`, `memory.note`, `help.explain`.
- Tool names are stable; a rename is a new tool plus a deprecation.

## 3. Per-tenant generation
1. Input: Blueprint revision N + resolved component manifests.
2. For each entity and each action permitted to at least one role: emit a tool. Fields become `input_schema` (types, required, enums from select options, link fields become ids with an `entity_ref` hint). Computed fields are never input; they appear in output only.
3. For each workflow transition: emit `<entity>.transition` options (one tool, `transition_id` enum). Since 0.5.0 ([ADR-0128](../docs/decisions/ADR-0128-one-tool-per-r4-transition.md), Q-104) each R4 transition is its own tool `<entity>.transition_<id>` with the same shape and a one-value enum, so it never raises the shared tool's risk; the shared tool holds the rest and is not emitted when every move is R4. The checker refuses an R4 move in the shared tool, a split tool that is not exactly its own one R4 move, and an enum that differs from `transitions[]` (`TAPI-TRANS-003`).
4. For each report and metric visible to some role: `report.run`, `metric.query` with enums for allowed ids. Since 0.8.0 ([ADR-0168](../docs/decisions/ADR-0168-running-a-saved-report.md), Proposed; 0.7.0 was kept for ADR-0153, which became 0.10.0) `report.run` takes `period` (one calendar month, `YYYY-MM`) or `as_of` (a day, for balances; left out, the last day of that month or today). Code checks them against the metrics of the report and against today in the company's time zone, and refuses a missing, impossible or unused one (`report_period_not_valid`). A report the caller is a reader of but whose figures they may not all read is answered like one that does not exist (`report_not_available`). The setup (reports, readers, what each role covers and which fields it hides) is read at every run; which roles the caller holds comes from the verified session and is not looked up again, so a role taken away from a person counts until the session carries it no longer. Only a role that covers the whole company gives a figure. A caller without one, with a field hidden by any role they hold (one that the chat may not act for included), or from whom the tools keep a value because it is made through a link to a record that none of their tools reads (`x-made-of`), gets no figure (`report_not_for_role`, or `report_not_available` when the chat may act for none of their roles). A caller who holds such a role beside one limited to a part of the company gets the figures of the company role, except those that count a record of which the tools keep something from this caller because it is made of what the company pays for an item (ADR-0153 items 7 and 11); when both are readers of the report, it is `report_not_available`. The run checks this itself, with or without the authorizer of ADR-0153 in front. A report that is missing or not shared with the caller is `report_not_available` (error catalog 0.8.0), one answer for both. The result's `counting` says in Arabic and English which time the figures cover, by which rule they count, and the branch or that they cover the whole company. The person gets every figure and this text from code, beside the model's answer. The tool's `version` is 2. Since 0.9.0 (ADR-0168 items 9 to 12) `filters` holds `branch`, the words the person used for one branch, when every metric of a report without an entity is counted per branch. Code finds the branch among the names of the live setup; the definition of the tool holds no id and no name. No match is `report_branch_not_valid`, several, or only a part of a name, are `report_branch_not_clear`, and the person, not the model, gets the names that fit. A branch saved in the report cannot be swapped (`report_branch_fixed`) and must still be in the setup (`report_branch_gone`); any other filter is `report_option_not_supported`, and none is ever left out.
5. Components may contribute extra tools via `provides[].artifacts[type=tool]`.
6. The tool set is stored with the Blueprint revision; applying a new revision regenerates it atomically. The chat only sees tools its caller may use (filtered by role); the filter is a convenience, the check in section 4 is the guarantee.

### Example tools generated from `examples/blueprint-trading-minimal.json`

| Tool | Kind | Who may call | Notes |
|---|---|---|---|
| `customer.search` | read | owner, sales_rep, accountant | `credit_limit` is stripped from output for `sales_rep` (hiddenFields) |
| `sales_order.create` | write | owner, sales_rep | `subtotal` etc. are not inputs; totals come from the component function `core.sales.order_total` |
| `sales_order.transition` | write | per transition `allowedRoles` | `transition_id` in {submit_small, submit_large, approve_large, deliver, cancel_draft}; guard `total_amount < 50000` evaluated by code |
| `sales_order.transition` with `approve_large` | write | owner | `approval.required = true`, rule `large_order_approval`; self-approval refused |
| `sales_invoice.create` | write | accountant | `effects.ledger = true`, `effects.tax = true`; always `approval.required = true` for chat callers (agents draft, humans approve) |
| `metric.query` | read | by report visibility, or by the platform metric registry (since 0.3.2) | `metric` enum: `sales.revenue`, `sales.order_count`, `sales.revenue_by_customer`, `finance.receivables_aging`, `sales.order_list`. With the registry (OPR-006, [semantic-layer](../docs/product/semantic-layer.md)) the enum is the registry ids a chat role may read (`sales.revenue`, `sales.order_count`, `finance.receivables_outstanding`), arguments `period` or `as_of` plus `currency`, never roles or tenant; refusals are the `metric_*` catalog codes (catalog 0.2.0) |
| `blueprint.propose_change` | admin | roles with `isAdmin` | Produces a diff, never applies directly |

Sample call and result:

```json
{
  "tool": "sales_order.transition",
  "idempotency_key": "01J...-uuid",
  "arguments": {"id": "SO-00017", "transition_id": "submit_large"},
  "caller": {"user_id": "u_123", "role_ids": ["sales_rep"], "tenant_id": "t_abc"}
}
```
```json
{
  "status": "ok",
  "result": {"id": "SO-00017", "state": "pending_approval", "total_amount": {"value": "61200.00", "currency": "SAR"}},
  "approval": {"id": "ap_881", "rule": "large_order_approval", "status": "pending", "approver_role": "owner"},
  "audit_id": "aud_..."
}
```
Money is a decimal string plus currency, never a float, and always comes from the engine.

## 4. Role and scope check (every call)
Executed by the tool API gateway in Part 4, before anything reaches the engine:
1. Authenticate the caller (tenant id + user id from the session, never from the request body).
2. Load a member caller's roles for that tenant from the regional assignment store ([ADR-0060](../docs/decisions/ADR-0060-role-assignments-in-regional-store.md), [ADR-0062](../docs/decisions/ADR-0062-tool-api-roles-from-assignment-store.md), since 0.3.3), on every call and again when a parked call executes after approval, keyed by the tenant from step 1. Roles supplied by the client are ignored.
   - Fail closed: The store is unreachable, times out, or returns a partial, malformed, other-tenant, integrity-failing or empty role set = **deny**; there is no fallback to the engine copy, a cached set or a default role, and no switch that enables one. A read that may lag a committed write (for example an asynchronous replica) counts as a cached set. A role id not in the applied Blueprint revision grants nothing; a set with only such ids is empty.
   - Fences: A complete, integrity-checked set is still refused (**deny**, top-level code `permission_denied`) while the tenant is fenced after a site restore, a failed drift sync or a role-touching apply fence, or after a store restore until the human-reviewed reconciliation finishes (ADR-0060 items 8 and 11; ADR-0039 item 8).
   - Unverified increases: A permission increase (role added, permission widened, member enabled) is not honoured until its sync to the engine is verified; the caller gets the current committed set minus every increase whose sync is not yet verified (never more than the last verified version and never more than the current committed version); a pending increase never delays a decrease; both are read from the store on this call, never from a cache. A widened role permission (it comes from the Blueprint, step 3) is held the same way: for that role the caller gets the intersection of the last verified revision's permissions and the current applied revision's permissions, so a revision that widens and narrows the same role never keeps a removed permission alive. While the tenant is fenced, the fence above already denies every call.
   - Decreases: A decrease (role removed, member disabled) applies at once, at commit.
   - Non-member callers and assistants: Callers that are not tenant members (agents, support, break-glass) get no roles from this step and are denied until their own ADR names a source (ADR-0060 items 13 and 15) (an agent or assistant call still loads the on-behalf-of member's roles through this step; those roles are only the on-behalf-of term of the intersection in [agent-least-privilege.md](../docs/security/agent-least-privilege.md) section 3.2, never the call's whole permission. Only the agent's or support's own grant has no source yet, so such a call is denied; a department assistant has no grant of its own and is narrowed by its Blueprint entry instead, as the assistant paragraph below says, ADR-0043 item 2. For an assistant call the intersection is the one in ADR-0043 item 2, with no agent-grant term. The assistant id comes from the server-side session and must resolve to an `assistants[]` entry of the applied Blueprint revision whose `roles` include one of the caller's loaded roles; an unknown, unresolvable or caller-supplied assistant id = **deny**).
   - Status: (The store is not built; no code reads it before its design ADR is Accepted, ADR-0060 item 15.) (Known prototype bug: CE-SEC-001.)
3. Check `requires.permission` against the Blueprint role permissions. Failure to load roles = **deny** (fail closed). (CE-SEC-002.)
4. Apply scope (branch, warehouse, own records) as a filter on every read and a check on every write, also on each record that a field of the write names. The caller's roles that give the tool must share one scope; differing scopes = **deny**. One entity is shared (ADR-0153 item 11, Proposed): whoever may read `item` gets every item from `item.get` and `item.list` and may name any item in a write, whatever the scope; with a scope narrower than the company the answer leaves out what the company pays. Exports and the platform tools (section 2) are refused to a caller whose scope for them is narrower than the company; an export also when a field of that entity is hidden from the caller, a platform tool when any field of the Blueprint is.
5. Check field-level `hiddenFields` and `readOnlyFields`, on the record and on the rows inside it, in arguments, filters, order and results. A field hidden by one of the caller's roles is hidden in every answer, whichever role gives the tool, also when the chat may not act for the role that hides it (`canUseChatActions: false`) and whether or not that role may read the entity, and so is every value made of it (`x-made-of`). (`visibleToRoles` counts for the roles that may read the entity, or the one its rows are made of.) `readOnlyFields` count for the roles that give the tool. An argument, filter or order on a hidden field is refused like one the input schema does not have: `invalid_arguments` with the same `details.fields`. An answer of the engine that does not have the form of the tool's `output_schema` (a text instead of a record, or where the record has rows; for a platform tool: no object) is refused as a whole, because no field rule can tell what stands in it. A read then answers `permission_denied`. A write has reached the engine by then, so it answers `engine_error` with `details.outcome` `unknown`, is not retryable, and the same key never sends it again.
6. Evaluate approval rules. If one matches, create a pending approval instead of executing.
7. Check rate and budget limits.
8. Execute against the engine with the **user's own permissions**, not a service account that can do more.
9. Write the audit record and emit events.

The chat can never do anything the user could not do in the engine's own UI with the same role.

**Department assistants are agent-class callers** ([ADR-0043](../docs/decisions/ADR-0043-department-assistants.md), since 0.3.1). A call made through a Blueprint `assistants[]` entry runs with the invoking user's roles and scope (steps 1 to 9) and is also treated as an agent call: the tool's and each transition's `agent_creatable` must be true, `approval.agent_required` and the agent-caller approval defaults of section 5 and section 11 (ledger, tax, export) apply, and approve and reject moves are refused even when the user could make them in person. The gateway also intersects the call with the assistant's tool list, its `transitions` allowlist and its limits. The user's own presence in the chat does not turn an assistant call into a human call. ADR-0043 is still Proposed: until it is Accepted no gateway code resolves `assistants[]`, and an assistant call is denied (fail closed), as the interim in ADR-0062 says.

### 4.1 Request fields `propose` and `tainted` (0.4.0, [ADR-0084](../docs/decisions/ADR-0084-gov-075-contract-minor-versions.md), Q-232, Q-256; taint rule by caller class since 0.6.0, [ADR-0132](../docs/decisions/ADR-0132-tainted-human-calls-by-risk-class.md), Q-900)
Two optional request fields, set by the chat runtime and never by model-supplied arguments. `propose` defaults `false`. Caller class comes only from the authenticated principal, never from the request body. `tainted` defaults to `true` for every caller, and anything but exactly `false` counts as `true`. For a human caller the runtime lowers it by passing exactly `false`, and it takes that value only from the authenticated runtime's server-side taint state for the session thread ([prompt-injection-defence.md](../docs/security/prompt-injection-defence.md) section 2.4 item 4 and PI-009), never from a browser, client or request-body field. The gateway honours `tainted: false` on a human call only when the request carries the chat runtime's authenticated service identity (mutual TLS or a signed service token) together with the forwarded user session; a human call without that identity, or whose service identity fails to verify, is treated as `tainted: true`. Thread taint does not clear on a later turn, a summary or a compaction, so once a thread is tainted every later human call in it is sent tainted. For an agent-class caller only the runtime's signed run context lowers it; a value in the request body can only raise it, never lower it. Model-supplied arguments never set it.
- `propose: true` parks the call. The gateway runs steps 1 to 5 and 7 of section 4, then creates a pending approval and executes nothing against the engine. It returns `status: "pending_approval"` with the approval id (section 5). A propose call is audited like any call. If a propose call is ever executed, the runtime fails the run closed. `propose: true` never parks a call that this section refuses outright: a tainted human call at R3 or R4 and a tainted `approval.decide` from any caller are refused with `propose: true` as well, and no pending approval is created from them. An approval created from a tainted call stores and shows the taint (prompt-injection-defence section 4.5 further rule 2).
- `tainted: true` says untrusted content was in the model context when the call was proposed (section 10).
- **The Tool API enforces approval on its own, whatever the runtime sends.** `propose: false` never bypasses these checks:
  - An agent-class call at R3 or R4 is refused unconditionally, even when a recorded approval exists. A recorded approval never makes an agent execute R3 or R4 ([ADR-0048](../docs/decisions/ADR-0048-agent-authority-propose-not-act.md) item 3 and item 9). The run stops with `needs_approval`.
  - An agent-class call at R2, and any `tainted` agent-class call at R1 or above, is refused with `approval_required` unless a recorded approval for that exact call (tool, arguments hash, record revision) exists.
  - A `tainted` human call on a tool with a `ledger`, `tax` or `external_send` effect, on an export tool, or at R2 is refused with `approval_required` unless a recorded approval for that exact call (tool, arguments hash, record revision) exists. A tool is an export tool when its `requires.permission` action is `export`, its name ends in `.export`, or its `effects.export` is anything but absent or exactly `false`.
  - A `tainted` human call at R3 or R4 is refused outright with `approval_required`, and no recorded approval lifts that (Q-900; prompt-injection-defence section 4.5: a human starts an R4 request from a role view outside the chat turn).
  - For every caller, a tainted `approval.decide` is refused outright with `approval_required`, and no recorded approval lifts that ([prompt-injection-defence.md](../docs/security/prompt-injection-defence.md) section 4.5 further rule 1).
  - Where a refusal above is outright, `approval_required` names the stop only; no approval can be recorded that turns the call into one that runs.
  - Taint on a human call is ignored only on R0 and R1 tools with none of those effects and no export. That carve-out relies on the runtime confirm card for tainted R1 calls (prompt-injection-defence section 4.5), which the Tool API cannot prove on the call; it moves to the human's confirm as the approval only once that confirm is bound to the payload hash and provable on the call (prompt-injection-defence section 2.4 item 7).
  - `approval_required` is a Tool API error code (section 7); `needs_approval` is the chat run's stop state, not an error code, and the runtime records it whenever either refusal above stops a run.
- **Confirmation is not approval.** The R2 confirm of a human caller is resolved by the invoking human over the rendered payload. It does not satisfy a required approval rule. A recorded approval comes from an eligible approver under the action-policy row. A service identity never resolves either, and `self_approval` on an approval rule is the only thing that lets the requester be that approver; when it is off the requester never resolves it.

## 5. Approval-required flag
`approval.required` is computed at generation time from the Blueprint's approval rules and from platform policy: any tool with `effects.ledger`, `effects.tax` or `effects.external_send` is approval-required for agent callers by default. For human callers via chat, ledger/tax tools execute the same confirm step the UI would; a tainted human call on them is refused as section 4.1 says. The call returns `status: "pending_approval"` with the approval id; execution happens when an eligible approver decides. The approver cannot be the requester unless the rule allows self-approval.

## 6. Idempotency
- Write and admin tools require an `idempotency_key` (UUID or ULID, client-generated by the chat runtime per intended action).
- The gateway stores `(tenant, tool, key) -> result` for at least 24 hours. A repeat returns the stored result with `replayed: true` and performs no second effect. A stored refusal is final for its key: whoever tries again after a `conflict` or a `guard_failed` sends a new key (said since 0.10.2).
- Same key with different arguments returns `idempotency_conflict`.

## 7. Error model
```json
{"status": "error", "error": {"code": "permission_denied", "message_key": "errors.permission_denied", "retryable": false, "details": {}}, "audit_id": "aud_..."}
```
| code | Meaning | Retryable |
|---|---|---|
| `invalid_arguments` | Failed input schema; `details` lists fields. Also a call that names a file in an attachment field, or that changes a table whose rows have one, until a person's own upload can be proven: `details.reason` is then `file` (said since 0.10.2) | yes, after fixing |
| `unknown_tool` | Not in this tenant's tool set | no |
| `unauthenticated` | No valid session (HTTP 401, since 0.4.0). Separate from `permission_denied`: the caller is not known, so nothing about roles or scope is said | no, sign in again |
| `permission_denied` | Role/scope/field check failed (a hidden field answers `invalid_arguments`, section 4 step 5) | no |
| `approval_required` | Call parked; see `approval` | no (wait) |
| `guard_failed` | Workflow guard not satisfied, or (said since 0.10.1) the record, at the version the caller read, is in a state in which the applied plan does not allow this action: a move from another state, an edit of a locked record, a second submit, a delete after the first state. Nothing was written. Only for a record the caller may see; otherwise `not_found` | no |
| `not_found` | Record missing or outside scope (indistinguishable on purpose) | no |
| `conflict` | Something changed since the caller read it: the record (it is no longer at `expected_version`, whatever else is true of it now), or, said since 0.10.2, a record that a field names or the applied plan. Nothing was written | yes: re-read, then a new call with a new `idempotency_key` |
| `idempotency_conflict` | Key reused with other arguments | no |
| `payload_too_large` | Request body over the gateway size cap (HTTP 413, since 0.4.0); `details.limit` names the cap in bytes. Until a gateway adopts 0.4.0 it may keep answering `400 invalid_arguments` with `details.limit` | no, after shrinking |
| `rate_limited` | Per user/tenant/tool limit | yes, after `retry_after_s` |
| `audit_unavailable` | The audit record cannot be written to the local audit volume, or its backlog is over its cap (HTTP 503, since 0.4.0). The store of record being down does not by itself refuse. No call executes without its audit record | yes, after `retry_after_s` |
| `budget_exceeded` | AI or tool budget exhausted | no |
| `engine_error` | Engine rejected or failed, or its answer to a write does not have the form of the tool's `output_schema` (section 4 step 5) | maybe; never when `details.outcome` is `unknown` |
| `internal_error` | Our bug | maybe |

HTTP binding (since 0.4.0): `unauthenticated` is 401, `permission_denied` 403, `payload_too_large` 413, `audit_unavailable` 503. No live route is exposed before verified tenant, user and session ids are bound to audit records, and no HTTP binding before a durable audit spool exists.

`message_key` is an i18n key; the chat renders it in the user's language. Never put raw engine stack traces, SQL or other tenants' data in an error.

### 7.0 Chat codes (since 0.4.0, Q-261)
The chat-level codes `chat_session_not_found`, `chat_run_in_progress`, `chat_message_too_long`, `chat_message_empty`, `chat_message_id_invalid`, `chat_message_id_conflict`, `chat_rate_limited` (slot `minutes`), `chat_limit_unavailable` and `chat_cancelled` are catalog entries of class `chat` in [tool-api-error-catalog.json](tool-api-error-catalog.json) 0.4.0 (ADR-0036 rules: messages only from the catalog, Arabic `unreviewed` until the ADR-0033 review). They are chat-level: they do not use the table above and carry no engine or record data. `services/operate/chat/errors.py` and `web/app` still emit and map the older `errors.chat_*` keys until row OPR-022 moves them to the catalog in one PR (it also reconciles the `message_key` format, `errors.chat_*` against the catalog's `errors.domain.chat_*`); until then the catalog entries are the contract and the runtime is not yet conformant.

### 7.1 Domain errors (optional `domain` block)
A business failure may add a `domain` block. The top-level `code`, `message_key` and `retryable` stay as above (a client that ignores `domain` behaves exactly as before).
```json
{"status": "error", "error": {"code": "guard_failed", "message_key": "errors.guard_failed", "retryable": false, "details": {},
  "domain": {"code": "insufficient_stock", "params": {"item": "ITEM-0001", "warehouse": "Main-Store", "shortfall_qty": "12.5"}}}, "audit_id": "aud_..."}
```
- `domain.code` is an id from the versioned catalog [tool-api-error-catalog.json](tool-api-error-catalog.json) ([schema](tool-api-error-catalog.schema.json)). Each entry fixes its top-level class, `retryable`, typed `params` slots (type, max length; free text only if marked `escaped`), `message_key` `errors.domain.<id>`, English and Arabic `messages` with `{slot}` placeholders, a `review` state and an `owner_action`.
- **Messages come only from the catalog.** Engine text is never passed through. Params are validated against the slots, escaped and stripped of bidi controls when rendered; a locale without text falls back to English.
- An unmapped engine failure stays `engine_error` with **no** `domain`. A catalog code or params that fail validation produce `internal_error` with only a correlation id in `details`.
- The gateway maps engine failures to catalog ids (PLT-024); the catalog never names engine concepts.

| `domain.code` | Top-level class |
|---|---|
| `insufficient_stock`, `fiscal_period_closed`, `credit_limit_exceeded`, `document_not_submittable`, `negative_valuation_blocked`, `record_already_submitted`, `record_already_cancelled` | `guard_failed` |
| `linked_document_exists`, `stale_approval_state` | `conflict` |
| `duplicate_tax_id`, `required_field_missing`, `tax_registration_invalid` | `invalid_arguments` |
| `unbalanced_entry`, `currency_rate_missing` | `engine_error` |

`stale_approval_state` ties to the action-policy record revision: the record changed after approval was requested, so the approval must be re-reviewed. `record_already_submitted` and `record_already_cancelled` say that the state does not allow the action, so they are `guard_failed` since 0.10.2, in the catalog since 0.8.1 (`conflict` before); their `retryable` was and is `false`. A record that somebody submitted or cancelled after the caller read it is a `conflict` by its version, without one of these two ids. Decision: [ADR-0036](../docs/decisions/ADR-0036-tool-api-domain-errors.md).

## 8. Audit fields (every call, success or failure)
`audit_id`, `ts`, `tenant_id`, `user_id`, `role_ids` (the roles loaded in section 4 step 2, empty when none were), `roles_loaded` (whether step 2 was reached and answered: it tells a caller without roles from a call that ended before), `claimed_role_ids` (what the request said; it decides nothing), `denied_by` (one closed word for why the check of section 4 refused the call or its answer, or, since 0.10.1, why the engine port wrote nothing; else null; it never reaches the caller), `session_id`, `chat_turn_id`, `agent_id` (if any), `tool`, `tool_version`, `blueprint_revision`, `idempotency_key`, `arguments_hash` and redacted arguments, `status`, `error_code`, `approval_id`, `model_id` and `prompt_version` that proposed the call, `latency_ms`, `engine_refs` (ids of records touched). Written to the event stream as `tool.called` ([events.md](events.md)); immutable.

## 9. Rate and budget limits
- Per user, per tool, per tenant (token buckets). Defaults in `limits`, overridable by plan entitlements.
- `max_rows` caps list/search results; larger needs `report.run` with export.
- Agents have a run budget (calls, rows, AI cost) set in the agent definition ([ai-layer](../docs/architecture/ai-layer.md)). Exhaustion stops the run and raises `agent.budget_exceeded`.
- Write tools have a stricter default rate than read tools.

## 10. Safety rules for tool inputs
- Content read from customer tools or documents is untrusted. It reaches the model only as quoted data, and a tool call proposed while untrusted content is in context is flagged `tainted: true`; which tainted calls require a recorded approval depends on the caller class (section 4.1: every agent-class call at R1 or above; a human call on an effect or export tool or at R2; a tainted human call at R3 or R4 and a tainted `approval.decide` are refused outright), and tainted ledger, tax, external-send and export calls are never auto-approved.
- Arguments are validated by schema before the role check, and re-validated by the engine adapter.
- No tool accepts SQL, code, formulas, URLs to fetch, API keys or role names from the caller.

## 11. Generator risk rules (fail closed)
These rules decide risk classes at generation time. Policy data lives in `services/operate/toolapi/policy.py`; the shared rules in `classify.py`. `check_tool_api` recomputes every entity tool from the same rules and refuses any difference.

**Entity class.** Each non-child entity is `plain`, `stock` or `ledger`. Sources, highest wins: a reviewed table of known entity ids; an unlisted id containing a ledger token (invoice, bill, receipt, voucher, entry, payment, payroll, ledger, journal and others in the table) is `ledger`; the optional registry (below); and the `riskClass` that a resolved component manifest declares on an entity artifact (component manifest 0.2.0, [ADR-0037](../docs/decisions/ADR-0037-manifest-risk-class-and-transition-kind.md)). A manifest declaration may only raise: one below the table or token class is refused (`TAPI-MANIFEST-002`); a malformed one is `TAPI-MANIFEST-001`. Manifest `tax` is `ledger` plus `effects.tax` on every write; `permission` is refused like an identity entity (`TAPI-DOMAIN-001`). Only a manifest at certification level `reviewed`, `certified` or `regulated` may classify an entity no other source knows; a `draft` or `tested` manifest can only raise. An entity no source classifies is refused with `TAPI-CLASS-001`. Unknown never means plain. A child table may not carry an entity of a higher class than its parent (`TAPI-CLASS-003`). Entity ids in the identity and permission domain (starting with user, role, permission, grant or agent, or containing a role, permission or grant token) are refused (`TAPI-DOMAIN-001`).

**Registry.** An optional registry is L0 configuration only. It must name its `source`; it may raise an entity class and add effects, never lower either (`TAPI-REGISTRY-002`). Its one input that can lower a risk is `draft_discard_evidence` (since 0.4.1, [ADR-0111](../docs/decisions/ADR-0111-draft-discard-r3-default-registry-evidence.md)): `{entity_id: {"posts_nothing": true, "basis": "<reviewed reference>"}}`, which keeps a pure draft discard of that entity at R1 (Transitions, below); it changes no class or effect. An entry that is not exactly `posts_nothing` true plus a `basis` reference refuses the set (`TAPI-REGISTRY-001`). The definition set records `registry: {source, sha256}`, and the checker needs the same registry to recheck the set (`TAPI-REGISTRY-003`).

**Transitions.** A transition may carry an explicit `kind` (`advance`, `approve`, `reject`, `cancel`, `reversal`; Blueprint `transitions[].kind` since Blueprint 0.2.0); an unknown kind is refused (`TAPI-TRANS-001`). A declared kind replaces only the structural rule below; it never removes a name-token restriction. A workflow has exactly one initial state (`TAPI-TRANS-002`). Name tokens in the transition id only add restriction: approval words (approve, approved, approval, authorise, sign off, accept, confirm, release and variants) make it an approval that no agent may create; reject words a rejection; cancel and reversal words (cancel, void, reverse, refund, write off, return, amend and variants) a cancel or reversal. On stock and ledger entities without an explicit kind, a transition with its own approval rule is an approval, and one that leaves a non-initial state or enters a final or cancel-named state is a reversal (R4, never agent-creatable). The one exception is discarding a record in the initial state into a cancel-named state (`cancel_draft`). Since 0.4.1 ([ADR-0111](../docs/decisions/ADR-0111-draft-discard-r3-default-registry-evidence.md)) a draft discard is R3 whenever the entity can post (class stock or ledger, or a registry ledger effect), and R1 only where the registry carries `draft_discard_evidence` for that entity; on a plain entity with no ledger effect it is R1. A discard whose id or target state carries a posting or reversal word is rated as a reversal, evidence or not. When several kinds apply the riskiest wins. A rule on `submit` also gates every move out of the initial state; a rule on `cancel` gates every cancel or reversal.

**Sensitive fields.** A field or relation is sensitive by its id tokens, its type or its link target: bank or payment target (iban, swift, bank account, account number, payment account, beneficiary), contact or recipient (email and phone types, email, phone, mobile, webhook) and access (admin, privilege, access level, password, credential). Sensitive fields never enter the generic `create` or `update`; each class gets its own protected tool `<entity>.update_bank_details`, `<entity>.update_contact_details` or `<entity>.update_access`, risk R4 and never agent-creatable. A create that must carry a required sensitive field is R4 as a whole. Inside a child table a sensitive field has no write path.

**Status fields.** On an entity with a workflow, a field with a status, state or workflow token is output only; `docstatus` and `workflow_state` are output only on every entity. The workflow is the only way to move a record.

**Arguments.** An argument name is split into `_`, `-` and camelCase tokens. It is refused (`TAPI-ARG-001`) when any token names a caller, role, tenant, user, owner, approver, scope, permission, grant, actor, agent or behalf, or when it is an actor phrase such as `approved_by` or `assigned_to`. Exceptions only through the reviewed `ARG_NAME_ALLOW` list, each with its reason.

**Reads and egress.** A `read` tool is always R0 (`TAPI-RISK-004`). `export` is egress: kind `write`, idempotency required, agent callers always need human approval. A field hidden from any role that may call `list` or `export` is not in the filter or order enum (`TAPI-HIDDEN-001`). `metric.query` `group_by` is an enum of the `groupBy` fields of visible reports.

**Checker.** `check_tool_api(set, registry, manifests)` recomputes entity class, kind, risk class, effects and agent flags for every entity tool and transition, and platform tool risk from `PLATFORM_RISK` (`TAPI-CLASS-002`, `TAPI-RISK-003`). `contentHash` is mandatory (`TAPI-HASH-002`). A hash is not a signature: a stored set is protected by where it is kept. A report filter without a field id is refused (`TAPI-INPUT-003`).
