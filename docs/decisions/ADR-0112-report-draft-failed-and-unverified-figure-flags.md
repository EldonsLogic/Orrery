# ADR-0112: Report errors `report_draft_failed` and `report_unverified_figure`: not retried in the run, support as next step

Status: Proposed
Owner: eldon
Approved by: pending. Still needed: a security review by a different model (RULES 42), Eldon's line-by-line review and acceptance, the partner's review of the PR that holds this ADR.

Plan ID: OPR-008 (the folded OPR-039 part; PR #528 line-by-line item 4). Tier 3.

## Context
PR #528 (OPR-029) added the eight `report_*` entries to the Tool API error catalog. Its line-by-line item 4 found two misfits: `report_draft_failed` says "Please try again" but is `retryable: false` with owner action `contact_support`, and `report_unverified_figure` has owner action `fix_input` although the refused figure came from model-written text, not from the owner. The row asked to decide both once the `RPT-` wiring showed how the flags are used. That wiring is on main (`services/operate/runtime/errors.py`, `loop.py`):
- In Operate, `retryable` is read by the agent model, as the line `error: <class> retryable=<flag>` after a tool call; `true` tells it "calling again in this run may work". The loop enforces nothing on the flag: the run's tool-call cap and budget bound retries. The contract error object (`toolapi/errors.py`) also carries the flag to any Tool API client, but no code in `web/app/src` or `services/gateway` reads a catalog entry's flag today (the gateway edge sets its own for top-level codes). The person sees the catalog text (`message_key`), never the flag.
- The class sets the log level (`engine_error` at error, others at info) and is the `code` on the chat stream; only `budget_exceeded`, `rate_limited` and `permission_denied` change the run.
- Precedent: `rate_limited` stops the run because retrying inside it only spends model steps (SEC-009). In the catalog, `retryable: true` goes with `retry_later` or `retry_after_refresh`; a fault of hidden cause is `retryable: false` with `contact_support` and the text "If this continues, contact support" (`chat_limit_unavailable`).

Facts about the two codes (`services/operate/reports/builder.py`, unchanged here):
- `RPT-006` (`report_draft_failed`) is raised when the drafter port (the model) throws or returns something that is not an object. The cause is dropped on purpose (`from None`): a model outage, a budget or market refusal in the port, and a malformed answer all look the same.
- `RPT-008` (`report_unverified_figure`) is raised by `check_narrative` when model-written text holds a number, number word, date or unit that does not match a computed figure, and also when the result passed in is malformed. Nothing outside tests calls `check_narrative` yet (searched `services` and `web/app/src`). This ADR assumes its caller is Operate code that checks the model's narrative before the person sees it; the person did not write the text.

## Decision
1. **`report_draft_failed`**: class `engine_error`, `retryable: false` and owner action `contact_support` stay. The text changes so it no longer promises a retry: "The report could not be drafted. Ask for it in different words, or contact support if this keeps happening." (Arabic changed with it, still `unreviewed`.) Reason: the cause is hidden, so the runtime cannot tell a passing failure from a lasting one; an in-run retry is a second model call that spends budget and, for a budget or market refusal, cannot succeed. Asking in different words is a new request from the person, not a retry of the same call. It helps for a malformed answer only; for an outage, a budget or a market refusal it costs one more refused call, which is accepted because the cause is hidden and the text names support as the other way out.
2. **`report_unverified_figure`**: class `invalid_arguments` and `retryable: false` stay; owner action changes from `fix_input` to `contact_support`; the text keeps what happened and adds the next step: "... so it was refused. Ask for the report again, or contact support if this keeps happening." (Arabic changed with it, still `unreviewed`). Reason: the owner has nothing to fix. `retryable: false` does not tell a model, possibly steered by untrusted content, to re-submit text against a check whose number-word list is best-effort; each attempt would be another chance to slip a figure past it. A repeat by the person is accepted: it is a new request, checked by the same code and bounded by the tenant's budget. The flag is advice to the model, not a control: what bounds attempts is the run's tool-call cap, and every attempt is checked by the same deterministic code. The class stays because the refused text is the argument that failed a deterministic check and the info log level fits an expected refusal of model output; it also matches catalog precedent (`duplicate_tax_id` is `invalid_arguments` and not retryable), even though section 7 of `contracts/tool-api.md` says `invalid_arguments` in general is retryable after fixing.
3. **One flag per code.** `RPT-006` and `RPT-008` each cover more than one cause (above). They are not split here; `builder.py` is unchanged. A split, if wanted, is a later change with its own catalog ids.
4. **Contract.** Error catalog 0.4.0 to 0.4.1, a patch: no id, class, `retryable` or params change, so a client that switches on `code` or `retryable` behaves the same; only text and one owner action change. The patch level rests on that and on no reader of `owner_action` today; a later change to an owner action is a minor version once something reads it. Nothing reads `owner_action` today except the catalog validator (`toolapi/errors.py`, presence only). `contracts/README.md` lists 0.4.1; `contracts/tests/test_report_error_flags.py` holds the flags and the text rule (no "try again" next to `retryable: false`) for these two ids. The runtime reads the catalog, so `services/operate/{reports,runtime}/errors.py` need no change.

## Founder questions (open before acceptance)
- **Q1, `report_draft_failed` (recommended: as decided).** Alternative: `retryable: true` with `retry_later`, keeping "Please try again". It would let the model re-call the drafter once in the run, at the cost of a second model call that cannot help when the cause is a budget or market refusal.
- **Q2, `report_unverified_figure` class (recommended: keep `invalid_arguments`).** Alternative: `guard_failed`, which reads as "a check refused this" rather than "your input is wrong". It changes the top-level `code` clients see (a minor bump), with no caller in production yet.
- **Q3, `report_unverified_figure` retry (recommended: not retryable).** Alternative: `retryable: true`, so the model rewrites its narrative with only computed figures. The check stays deterministic either way; the cost is repeated attempts against the best-effort number-word list.

## Alternatives rejected
- **Leave both as they are:** the text and flags contradict each other, and `fix_input` tells the owner to fix something they did not write.
- **Keep catalog 0.4.0:** contracts README rule 1 versions every change (patch = clarification, the closest fit here).
- **A catalog-wide rule that a non-retryable entry never says "try again":** `chat_message_id_invalid` (not retryable, "Please try again") would fail it; that entry is outside this row and is left as it is.

## Consequences
- The model is told the same thing as before for both codes; the person gets a next step that matches the flags.
- Arabic text of both entries needs the native review (ADR-0033) with the rest of the catalog.
- When `check_narrative` gets its caller, count `report_unverified_figure` refusals per run and per tenant, and revisit Q2 and Q3 then.
- The add-report edit this ADR named as open is built under [ADR-0149](ADR-0149-save-a-drafted-report-through-the-change-path.md).

## Supersedes
none
