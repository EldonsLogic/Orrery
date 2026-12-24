# ADR-0160: Model-call 0.7.0, the `placeholder` transform for Egypt

Status: Proposed
Owner: eldon
Approved by: pending. Needs both founders (the partner runs the gateway that would accept these items) and the security review by a different model (RULES 42).

## Context
[ADR-0122](ADR-0122-egypt-placeholders-amend-q880-q881.md) lets a model call leave Egypt once only highly sensitive details are hidden: national id and passport numbers, bank details, salaries and the legally sensitive categories. Names and ordinary business details may leave. The step that swaps and restores them exists (`services/operate/privacy/placeholder.py`, OPR-045) and no model call uses it.

Two things were left open there: how the model-call contract names such an item, and how the gateway may accept it. [ADR-0088](ADR-0088-model-call-0-4-0-redact-transform.md) has one transform that clears the personal-data (PD) tag, `redact`. It does not fit: a swapped text still holds names, and it is free text, so the gateway cannot check it against a closed list of fields.

## Decision
1. **New transform.** Contract version 0.7.0 of `model-call` adds `transform: "placeholder"` to conversation items. It is valid only under `contract_version` `0.7.0`. Requests with `0.3.0` and `0.4.0` stay valid as they are. (0.5.0 to 0.6.1 changed text only; ADR-0122 still calls this version 0.5.0.)
2. **The item stays personal data.** It must carry `pd` and must not carry `pd_none`. `parents` names the item before the swap, `source` ends with `placeholder:highly_sensitive.v1` (for a user item too), and `data_class` and `trust` do not change. ADR-0088 stays true: only `redact` clears PD.
3. **All or nothing.** When one conversation item of a call is a `placeholder` item, every conversation item of that call is a `placeholder` or a `redact` item. Otherwise a text that skipped the step could hold `[[ID_1]]`, the model could repeat it, and the restore would put a real value there. The schema enforces this.
4. **Refused until both founders accept this record.** A placeholder item counts as PD like any other PD item, so a market that lets no PD leave refuses it (`pd_not_allowed`). No gateway code is needed for that. The gateway of today supports 0.3.0 and 0.4.0 only and refuses the whole request.

## Founder question 1: how may the gateway accept a placeholder item?
The gateway holds neither the map nor the hidden values. It can see that the text holds no long number and no IBAN. It cannot see a salary, a passport number with a letter, or a diagnosis that the caller forgot to hide. Q-881 refused a caller's bare `pd_none` for this reason, so this needs a knowing yes.

| Option | What it gives | What it does not give |
|---|---|---|
| **A. Label plus checks (recommended)** | The gateway accepts the item only for Egypt, only through its own entry in the market policy (never `pd_may_leave`), only from Operate's verified service identity, and only when its own check finds no long number, no IBAN and no altered placeholder. | It does not prove that every sensitive field was listed. |
| B. A separate service swaps and signs | Proof that the step ran. | The same gap: the list of values still comes from the caller. One more service sees the clear text and holds a key. |
| C. No acceptance | Nothing leaves. | No AI on their own data for Egyptian customers until a PDPC licence or a model hosted in Egypt (PLT-010). |

Recommendation: A. The gap of A and B is the same, and it is closed in Operate, before the wiring: one place builds every placeholder item, the values come from the tagged fields of the records in the call, and a test proves that no conversation item gets past that place.

## Founder question 2: which data class may take this route?
Recommendation: up to C3, in the same policy entry. The four hidden kinds of values are C3 themselves ([data-classification](../security/data-classification.md)), and mixed content takes the highest class, so a limit of C2 would leave the route without use.

C3 is also the label of content that nobody has classified yet, and the step cannot find an unlisted value in free text. So the recommendation has a second half: only records with tagged fields and the turns of the conversation itself become placeholder items. Uploaded files, scans and inbound customer messages do not take this route.

## Alternatives rejected
- Clear the PD tag after the swap (`pd_none`): names stay in the text, so the label would be false.
- Widen `redact`: its promise is a closed list of typed fields that the gateway checks completely. Free text would end that.
- `pd_may_leave=True` for Egypt: it would let every PD item leave, swapped or not (ADR-0122 forbids it).
- The gateway swaps: clear values and the map would then be in the gateway, which never redacts (PLT-043).

## Consequences
- **Partner, after a yes (PLT-043):** support for `0.7.0`, the policy entry for Egypt, and the checks of option A. The number and IBAN rules must come from one reviewed source, as with `redact`; Operate supplies a check that loads on its own.
- **Eldon, after that (OPR-045):** the wiring under the rules of ADR-0122. The Egypt market gate in `services/operate/privacy/market.py` stays closed until then.
- **Limits to know:**
  - A salary, a passport number or a diagnosis that a person types in the chat is hidden only if a record in the same call lists it.
  - The provider sees the kind of each hidden value and which ones are equal.
  - A reply is compared with its `output_schema` as it came. A field that must be a number fails when the model answers with a placeholder.
  - A replayed reply is restored with the values of the retry, not of the first call.
- **Law:** whether such a text is still personal data under Law 151/2020, and whether this route is allowed, is UNVERIFIED until counsel answers (CMP-019, LEG-022).

## Supersedes
None. Amends [ADR-0088](ADR-0088-model-call-0-4-0-redact-transform.md) (one more transform, which does not clear PD) and proposes an answer to the first two open points of [ADR-0122](ADR-0122-egypt-placeholders-amend-q880-q881.md).
