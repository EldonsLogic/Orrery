# ADR-0160: Model-call 0.7.0, the `placeholder` transform for Egypt

Status: Proposed
Owner: eldon
Approved by: pending. Needs both founders (the partner runs the gateway that would accept these items) and the security review by a different model (RULES 42).

## Context
[ADR-0122](ADR-0122-egypt-placeholders-amend-q880-q881.md) lets a model call leave Egypt once only highly sensitive details are hidden: national id and passport numbers, bank details, salaries and the legally sensitive categories. Names and ordinary business details may leave. The step that swaps and restores them exists (`services/operate/privacy/placeholder.py`, OPR-045) and no model call uses it.

Two things were left open there: how the model-call contract names such an item, and how the gateway may accept it. [ADR-0088](ADR-0088-model-call-0-4-0-redact-transform.md) has one transform that clears the personal-data (PD) tag, `redact`. It does not fit: a swapped text still holds names, and it is free text, so the gateway cannot check it against a closed list of fields.

## Decision
1. **New transform.** Contract version 0.7.0 of `model-call` adds `transform: "placeholder"` to conversation items. It is valid only under `contract_version` `0.7.0`. Requests with `0.3.0` and `0.4.0` stay valid as they are. (0.5.0 to 0.6.1 changed no schema; ADR-0122 still calls this version 0.5.0.)
2. **The item stays personal data.** It must carry `pd` and must not carry `pd_none`. `parents` names the item before the swap, `source` ends with `placeholder:highly_sensitive.v1` (for a user item too), and `data_class` and `trust` do not change. The schema refuses every other step id; a new one needs a new contract version. ADR-0088 stays true: only `redact` clears PD.
3. **All or nothing.** When one conversation item of a call is a `placeholder` item, every conversation item of that call is a `placeholder` or a `redact` item. Otherwise a text that skipped the step could hold `[[ID_1]]`, the model could repeat it, and the restore would put a real value there. The label `redact` alone is not enough: in such a call every `redact` item must pass the check of the redaction step, otherwise the call is refused. A real output of that step cannot hold a placeholder. The schema states the rule for the labels and refuses a square bracket in the text of such a `redact` item; the rest is for the gateway's own check (see Consequences).
4. **Refused until both founders accept this record.** Every request with `contract_version` `0.7.0` is refused (`invalid_request`, `schema`), under every market policy. What keeps an Egypt call out today is the market gate in Operate (`services/operate/privacy/market.py`): the chat runtime and the scheduler refuse every model call for an Egyptian company there, before anything reaches the gateway. The gateway's check function (`services/gateway/redact_check.py`) refuses `0.7.0` too, because it supports 0.3.0 and 0.4.0 only, but only tests call it so far, so it alone keeps nothing out. Operate's stand-in for tests (`services/operate/runtime/model_call_fake.py`) refuses `0.7.0` as well. After a yes the item still counts as PD.

## Founder question 1 (answered 2026-12-30): how may the gateway accept a placeholder item?
The gateway holds neither the map nor the hidden values. It can see that the text holds no long number and no IBAN. It cannot see a salary, a passport number with a letter, or a diagnosis that the caller forgot to hide. Q-881 refused a caller's bare `pd_none` for this reason, so this needs a knowing yes.

| Option | What it gives | What it does not give |
|---|---|---|
| **A. Label plus checks (recommended)** | The gateway accepts the item only for Egypt, only through its own entry in the market policy (never `pd_may_leave`), only from Operate's verified service identity, and only when its own check finds no long number, no IBAN and no altered placeholder, and every `redact` item of the call passes its check. | It does not prove that every sensitive field was listed. |
| B. A separate service swaps and signs | Proof that the step ran. | The same gap: the list of values still comes from the caller. One more service sees the clear text and holds a key. |
| C. No acceptance | Nothing leaves. | No AI on their own data for Egyptian customers until a PDPC licence or a model hosted in Egypt (PLT-010). |

Recommendation: A. The gap of A and B is the same, and it is closed in Operate, before the wiring: one place builds every placeholder item, the values come from the tagged fields of the records in the call, and a test proves that no conversation item gets past that place.

**Both founders said yes to this (option A) on 2026-12-30:**
- Eldon, by button, asked "Before an AI request leaves Egypt, our program swaps sensitive details for codes. Names stay, and it can't prove that none was missed. May the request still be sent (#1053)?", answered "Yes, after own checks (Recommended)" ([#1053](https://github.com/EldonsLogic/Orrery/pull/1053#issuecomment-8230222575)). The rest of that comment is a note of the coordinator (an AI model) and no part of the clicked answer: Egypt only, from our chat only, and that Eldon was told that a missed salary could leave the country.
- The partner answered "A" to the same question ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)).

**Open point of this record: chat runs and scheduled runs.** "From our chat only" stands in the coordinator's note and in neither founder's answer. Option A says "Operate's verified service identity", which covers a chat run and a scheduled run alike, and `purpose` is `agent` for both. The verified caller differs today (`actor_kind` is `user` in a chat run and `agent` in a scheduled run), but no rule uses that. Before a gateway accepts a placeholder item, this record must say whether scheduled runs may take the route, and what tells the two apart. It is not decided here.

## Founder question 2 (answered 2026-12-30): may the route be used before a lawyer confirms the law?
**The law is not confirmed.** Whether such a text is still personal data under Law 151/2020, and whether this route is allowed, is UNVERIFIED (CMP-019, LEG-022). For model calls only, the [real-data checklist](../compliance/real-data-and-live-posting-checklists.md) (EG-RD1, O9) lets both founders record that they accept the legal risk before counsel answers. Both chose that on 2026-12-30, against the advice given with the question (wait for a lawyer):
- Eldon, by button, asked "May company records and chat messages go abroad this way only after a lawyer confirms that Egypt's law allows it, or now at your own legal risk (#1053)?", answered "Now, we take the risk" ([#1053](https://github.com/EldonsLogic/Orrery/pull/1053#issuecomment-8230235225)).
- The partner answered "B", which stood for: accept the risk now, in writing, together with Eldon ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)).

Eldon's answer is about the time: now, and not only after a lawyer confirms. The question named company records and chat messages and no data class. Two comments add the limits: AI model calls after the placeholder step only, and no uploaded files, scans or inbound customer messages (the coordinator's note under Eldon's answer, and the partner's comment). Nothing is switched on by this, and the answers to both questions do not accept this record as a whole. EG-RD1 and O9 of the checklist name the acceptance.

**Open point of this record: the highest data class.** "Up to C3" stands in the partner's comment only; Eldon was not asked about a class.

Recommendation: up to C3, in the same policy entry. The four hidden kinds of values are C3 themselves ([data-classification](../security/data-classification.md)), and mixed content takes the highest class, so a limit of C2 would leave the route without use.

C3 is also the label of content that nobody has classified yet, and the step cannot find an unlisted value in free text. So the recommendation has a second half: only records with tagged fields and the turns of the conversation itself become placeholder items. Uploaded files, scans and inbound customer messages do not take this route.

Only Operate can enforce this second half; the gateway cannot check it. The swap replaces the `transform` label, so `ocr` or `parse` is gone, and a pasted text looks like any turn of the user.

## Two more sentences of the contract (added 2026-12-31)
Both are words of `contracts/model-call.md` in the same version 0.7.0. The gateway on `main` works this way already (`services/gateway/router.py`).
1. **The shared platform layer refuses, it does not lower (Q-904, section 6 item 2).** When that layer is the one that does not fit, the call is refused (`budget_refused`). The output limit is lowered only on the tenant's own layers. Reason: security. A limit lowered by the platform layer tells a tenant something about what others spend. Rejected: lower it there too, exactly or in coarse steps.
2. **The audit id is the verified session's `correlation_id` (Q-906, section 1 rule 2).** The value in the body is neither used as the audit id nor compared. Reason: security. A caller must not choose its own audit id. Rejected: take the body's value, or refuse a call when the two differ.

Both are also the least work. Who decided: the partner, 2026-12-31, "A as recommended for all opened cards" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8253059538)); for Eldon's side the coordinator (an AI model), on Eldon's general word of 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8253665247)). Eldon has not read them.

How our side meets them (2026-12-31):
- Operate makes one audit id for each run (`new_audit_id` in `services/operate/agui/ports.py`) and builds the verified context with it. The run id that an AG-UI client sends stays the stream's name of the run; `data.run_id` of its events holds the fixed-form name that `client_ref` (same file) makes from it, always the same one for the same id. The event `agent.run_started` holds that name and the audit id, so it joins a run with its audit lines, its spans and its usage events. A repeated run id gets a new audit id.
- A scheduled run has the run id that the scheduler makes as its audit id; no client sends one.
- The fake port (`services/operate/runtime/model_call_fake.py`) follows both sentences.

Open for the partner (gateway): the router copies `trace.audit_id` of the usage event from `ModelCallRequest.audit_id`, a field that the calling code fills. Operate and the demo host fill it with the id of the verified context. The gateway should take it from that context itself, so that no caller can leave it out or send another.

## Alternatives rejected
- Clear the PD tag after the swap (`pd_none`): names stay in the text, so the label would be false.
- Widen `redact`: its promise is a closed list of typed fields that the gateway checks completely. Free text would end that.
- `pd_may_leave=True` for Egypt: it would let every PD item leave, swapped or not (ADR-0122 forbids it).
- The gateway swaps: clear values and the map would then be in the gateway, which never redacts (PLT-043).

## Consequences
- **Partner, after a yes (PLT-043):** support for `0.7.0`, the policy entry for Egypt, and the checks of option A. The number and IBAN rules must come from one reviewed source, as with `redact`; Operate supplies a check that loads on its own.
- **Rules the gateway's own check must hold (same row).** `services/gateway/redact_check.py` is a hand-written part of the schema, so a change of the schema does not reach it:
  - all or nothing: beside a `placeholder` item only `placeholder` and `redact` items;
  - a `placeholder` item only under `0.7.0`, with `pd`, without `pd_none`, with a parent, and with exactly `placeholder:highly_sensitive.v1` at the end of `source`;
  - `redact` allowed under `0.7.0` too (today 0.4.0 only), and in a call with a `placeholder` item every `redact` item must pass its check, otherwise the call is refused.
- **Eldon, after that (OPR-045):** the wiring under the rules of ADR-0122. One of them needs a guard of its own: `restore_value` puts values back in every text field of the arguments it is given, so the wiring calls it only for the tools and fields that may receive such a value, and a test holds that list. The Egypt market gate in `services/operate/privacy/market.py` stays closed until then.
- **Limits to know:**
  - A salary, a passport number or a diagnosis that a person types in the chat is hidden only if a record in the same call lists it.
  - The provider sees the kind of each hidden value and which ones are equal.
  - A reply is compared with its `output_schema` as it came. A field that must be a number fails when the model answers with a placeholder.
  - The restore knows which placeholders the call issued and nothing about where they belong. The model can put an issued placeholder in any text field of a tool's arguments, or on another person's line, and the restore fills in the real value there.
  - A replayed reply is restored with the values of the retry, not of the first call.
- **Law:** UNVERIFIED until counsel answers (CMP-019, LEG-022); see question 2.

## Supersedes
None. Amends [ADR-0088](ADR-0088-model-call-0-4-0-redact-transform.md) (one more transform, which does not clear PD), narrows decisions 1 and 2 of [ADR-0054](ADR-0054-model-call-contract.md) (Proposed; the two sentences above) and proposes an answer to the first two open points of [ADR-0122](ADR-0122-egypt-placeholders-amend-q880-q881.md).
