# ADR-0132: Tainted human calls refused by risk class and effect (Tool API 0.6.0)

Status: Proposed
Owner: eldon
Approved by: pending. The answer exists: Q-900, answered 2026-12-17 (Eldon, verbatim "confirm on 1": option (c), keyed on risk class). Still needed: an independent security review by a different model and Eldon's line-by-line review of the PR that holds this ADR (Tier 3, contract and approval floor), and the partner's review.

Plan ID: OPR-021 (Tier 3).

## Context
`contracts/tool-api.md` section 4.1 said, since 0.4.0, "for a human caller `tainted` is ignored". Section 10 said a tainted call at R1 or above always needs a recorded approval and tainted ledger, tax and external-send writes are never auto-approved ([prompt-injection-defence.md](../security/prompt-injection-defence.md) section 4.5). The two contradict for a human caller. The call service (`services/operate/toolapi/calls.py`, `_gate`) already took the fail-closed reading. Q-900 asked which rule holds; the answer is option (c), with the amendment that `export` counts as an effect. The answer also requires 4.1 to be reconciled with section 10 before any route binds.

## Decision
1. **Default.** `tainted` defaults to `true` for every caller; anything but exactly `false` counts as `true`. For a human caller the runtime lowers it by passing exactly `false`, taken only from the authenticated runtime's server-side taint state for the session thread (prompt-injection-defence 2.4 item 4, PI-009), never from a browser, client or request-body field; thread taint does not clear on a later turn, so every later human call in a tainted thread is sent tainted. The gateway honours `tainted: false` on a human call only when the request carries the chat runtime's authenticated service identity (mutual TLS or a signed service token) together with the forwarded user session; a human call without that identity, or whose service identity fails to verify, is treated as `tainted: true`. For an agent-class caller only the signed run context lowers it, and a request value can only raise it. Model-supplied arguments never set it. This matches `CallRequest.tainted` and the exact-boolean check in `ToolCallService.call`.
2. **Agent-class callers.** Unchanged: a tainted agent-class call at R1 or above needs a recorded approval for that exact call.
3. **Human callers.** A tainted human call on a tool with a `ledger`, `tax` or `external_send` effect, on an export tool, or at R2 is refused with `approval_required` unless a recorded approval for that exact call exists (none can exist before the approval store, OPR-004, so today it is refused). A tainted human call at R3 or R4 is refused outright with `approval_required`, and no recorded approval lifts it (the Q-900 answer says refused on R3 and R4; prompt-injection-defence 4.5 says a human starts an R4 request from a role view outside the chat turn). A tainted `approval.decide` is refused outright for every caller, with no recorded-approval escape (prompt-injection-defence 4.5 further rule 1; an approval of an approval decision would be circular). For an outright refusal the code `approval_required` names the stop only; no approval can be recorded that lets the call run. Taint on a human call is ignored only on R0 and R1 tools with none of those effects and no export.
4. **Export.** A tool is an export tool when its `requires.permission` action is `export`, its name ends in `.export`, or its `effects.export` is anything but absent or exactly `false` (the `_is_export` test). A bulk export is egress (contract section 11).
5. **Reading of the answer.** The verbatim answer says the taint is ignored "only on R1 tools with no effect". R0 reads are always allowed under taint (prompt-injection-defence 4.5, R0 row), and the Recommended option text names "R0 and R1", so the contract says R0 and R1. The answer does not name R2; option (c) lists only R0 and R1 as the classes where taint is ignored, so a tainted human R2 call is refused. The code already does both.
6. **Dependency.** The R1 carve-out relies on the runtime confirm card for tainted R1 calls (prompt-injection-defence 4.5 and 8.3), which the Tool API cannot prove on the call. Option (b) replaces it once a confirm bound to the payload hash is provable on the call (prompt-injection-defence 2.4 item 7); that move needs its own ADR.
7. **Contract.** Tool API 0.5.0 to 0.6.0. Sections 4.1, 5 and 10 now state one rule; 4.1 has one bullet per refusal (approvable, human R3 and R4 outright, `approval.decide` outright) and names the error code. While the major is 0 a minor may break (contracts README rule 1), and this one does: a tainted human call on an effect, export or R2 tool that the old 4.1 wording let through is now refused. `contracts/tests/test_tool_api_taint_rule.py` pins the wording and drives `_gate` over the cases in item 3.
8. **`propose`.** `propose: true` never parks a call that item 3 refuses outright: no pending approval is created from them. An approval created from a tainted call stores and shows the taint (4.5 further rule 2). No code reads `propose` yet; the gateway that does must follow this.

## Alternatives rejected
- **(a) Stricter rule on every tool:** a tainted call needs a recorded approval on every tool at R1 or above, for every caller. It holds with no runtime help, but it adds approval friction on every R1 human call in a tainted thread. Not chosen by the Q-900 answer; it stays the fallback if the confirm card cannot be shown to work.
- **(b) The human's confirm is the approval, taint ignored for humans:** needs a confirm bound to the payload hash and provable on the call, which does not exist yet. The planned next step (item 6), not now.
- **A rule keyed on effects alone:** would let `approval.decide` and `customer.update_contact_details`, which carry no effect flag, through under taint.

## Consequences
- No code change: `toolapi/calls.py` already enforces this rule; the contract now matches it and a contract test pins the two together.
- A runtime must pass `tainted=False` for any human call to run on a tool the carve-out does not cover; with taint set, those calls stop at `approval_required` until the approval store exists (OPR-004).
- No route binds before this ADR and the security review are accepted (Q-900 condition).

## Supersedes
none. Narrows the sentence "For a human caller `tainted` is ignored" of the 0.4.0 contract ([ADR-0084](ADR-0084-gov-075-contract-minor-versions.md)); ADR-0084 itself is not edited.
