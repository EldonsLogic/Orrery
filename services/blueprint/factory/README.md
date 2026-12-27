# factory (BPL-015, BPL-017)

The component factory: the sandbox check (`runner.py`, BPL-015), AI drafting (`drafting.py`), human promotion (`promotion.py`), static analysis ([analysis](analysis/README.md)) and AI-drafted tests and translations ([codegen](codegen/README.md)). The sandbox check and promotion are described in the [service README](../README.md#component-factory-sandbox). This file covers drafting. The gate is `approval.py`, the shared text checks `vet.py`, the prompts `prompts.py`, the texts a person reads `labels.json`.

## Drafting starts from an approved record
```python
from factory.drafting import Drafter
out = Drafter(port, principal, sandbox_root, owner, audit, source).draft(record_id, now, attempt=1)
# Outcome: status drafted | refused | model_refused, code, reason, record, draft_dir, labels {"en", "ar"}
```
AI drafts two parts of a component: `draft` writes the component, `draft_tests` the tests and translations of the approved draft ([codegen](codegen/README.md)). They are one path with two prompts: everything in this section and the table below holds for both, and each part has a folder, a call and an audit record (`part`) of its own. `requires_human_review` is always true.

`source` is the host's [component_request](../component_request/README.md) store (BPL-016), which holds the seal key and does not start with a weak one (under 32 bytes). The host wires it, like the model port and the verified principal. The call names a record id and nothing else: no need, title, description or approval can be passed in. Rule: Q-424 and [ADR-0065](../../../docs/decisions/ADR-0065-ai-drafted-components-enter-factory-as-drafts.md) (Proposed).

Order: platform staff check, read and verify the record, build the request from it, content checks, one model call, draft checks, static sandbox check, `pending` audit record, **read and verify the record again**, move into place, final `drafted` audit record. Except `record_changed_while_drafting`, every refusal below comes before the model call; the second read refuses with the same codes and removes the draft.

| Code | Reason | Cause |
|---|---|---|
| `FDR-001` | `record_id`, `attempt`, `now`, `schema` | Not a record id (`CR-` and 16 hex characters), not a whole number from 1, a time that is malformed or before the approval, or approved text the drafting schema does not take |
| `FDR-014` | `reserved_or_existing_component_id` | Another component in either library folder, at any level, already uses the component id, as its id or as a capability; `hits` names it. Checked at every read of the record, at promotion too (`PRM-009`). The same code before the model call: the first part of the id is reserved or already in use in `components/` |
| `FDR-016` | `record_not_found` | No such record |
| `FDR-017` | `status_<status>` | Not approved: requested, drafted, in review, rejected, refused, parked, withdrawn, or any status BPL-016 adds later |
| `FDR-017` | `no_human_decision` | Marked approved, but the decision and the last history event do not name the same human at the same time |
| `FDR-017` | `decision_not_for_this_draft` | The decision, or one of the two approvals, covers another draft or another need |
| `FDR-017` | `two_approvers_needed` | Not exactly two approvals by two different people that the record's history confirms |
| `FDR-017` | `approver_took_part` | One of the two approvers asked for the need, drafted or submitted the request (also before it was opened again), or attested something about it, by the record or its history. The store refuses such an approval already (`CRQ-012`); this is the second look, at every read of the record, at promotion too (`PRM-009`) |
| `FDR-017` | `hidden_text` | A text of the record holds a character nobody sees, so the approvers did not see all that the model would read. The store takes none in ([where the check stands](../component_request/README.md#characters-nobody-sees)); this is for a record from before that. Nothing is cleaned or changed. Checked at every read of the record, at promotion too (`PRM-009`) |
| `FDR-017` | `founder_approval_needed` | Neither approver is a founder now. The host's list is asked again at every read of the record, at promotion too (`PRM-009`), so a founder who left no longer counts |
| `FDR-017` | `founder_list_unreadable` | The host's list of founders is missing, empty or cannot be read |
| `FDR-018` | `wrong_key_or_changed_after_sealing` | The seal does not verify, or the store has no key for it. A keyed seal cannot tell the two apart |
| `FDR-018` | `draft_changed_after_sealing` | The stored draft does not match its digest |
| `FDR-018` | `older_copy_put_back` | The seal is good, but the store knows a later version of the record, or has no mark for it |
| `FDR-018` | `record_changed_while_drafting` | Still valid, but another version than the one the model was asked about |
| `FDR-019` | `library_covers_the_need` | Superseded: a component in `components/` or `services/blueprint/library/`, at any level, already provides the need. `hits` names it |
| `FDR-020` | `record_malformed`, `record_unreadable`, `not_the_request_store` | The record or the store cannot be trusted or read |
| `FDR-020` | `library_unreadable` | A library folder is missing, empty, not readable or holds a link of any kind, or a file in it is broken |

`FDR-003` with the reason "the text names the underlying engine" (ADR-0016): the engine's name is in the request, or anywhere in the draft except the manifest's `engineCompatibility`. Caught: any letter case; spaces, hyphens, underscores, invisible characters or other separators inside the name; accents; full-width letters; the Cyrillic and Greek look-alikes of `component_request/text.py`. Not caught: digits for letters, other look-alikes (such as small capitals), Arabic spelling, a name escaped or computed inside Python code, or a separated name whose first part is stuck to the word or single letters before it. Refused although ordinary: a word that holds the name (a cafe's drink), and words that spell it from the start of one ("ERP. Next visits").

**Hidden or hostile text in the draft** (`FDR-006`, `hostile_text`): characters nobody sees, instruction-like phrases, e-mail addresses, phone numbers, web addresses and keys, in the manifest, a file, a file name or the decoded texts of a JSON file. The tests part has the same check, `vet._no_hostile` (`FGN-008`). The samples that settle it are in `../tests/factory/test_drafting.py` (`GOOD_CODE`, `BAD_CODE`, `OVER_REFUSED`, `SEEN`, `UNSEEN`).

- **Characters nobody sees** (`hidden` in `../component_request/text.py`) go by class, so a new one is covered: every control, format, private and unassigned character, every character with the Unicode property `Default_Ignorable_Code_Point` (with the ranges Unicode keeps for more of them), every space but the ordinary one, a tab and a line break, and six blank glyphs for which Unicode has no property. Arabic with vowel marks, Persian letters and ordinary emoji pass, also `⚠️` and `❤️` with one style mark after the symbol (after any symbol from U+2100 on, so also after the few that have no emoji form, where it shows nothing). Refused although ordinary: the zero-width non-joiner of Persian, emoji joined into one (a family), a number in a box, a no-break space. Not looked at: how many spaces or tabs there are, also at the end of a line.
- **Web addresses:** any `scheme://`, `www.`, `//host.end`, a host that ends in .com, .net, .org, .edu, .gov or .biz, and one of 27 shorter endings (.io, .sa, .ae and others) with a path or a port. Not recognised: another ending without a scheme (`evil.example`), or an address in words. In code `row.net` and `row.org` are fields, so there these two endings count only with a path, a port or a further ending.
- **Accepted:** a date with its separators, Gregorian or Hijri (`2026-01-15`, `15.01.2026`, `1447-07-26`), also with a time; `cursor.execute(q)`; digits spread over several lines of code; in `engineCompatibility`, version numbers such as `15.126.0`.
- **Refused although ordinary:** eight digits or more in a row, also as a decimal or a date without separators, because nine digits are a mobile number in Saudi Arabia without its zero (`100_000_000` passes); `token = name.split()`, because `token` is a word of the access list as well; the word "execute" outside a method call.
- **Not recognised:** the name of a person or a company, a phone number split over two lines of code, and code that reaches the same end another way. A path held in a variable (`p = '/etc/hosts'`, then `open(p)`) passes the static analysis. Drafted code is not run, and the reviewer at promotion reads every line for these.

Codes `FDR-001` to `FDR-020` are listed in `approval.py` and explained in ADR-0065. Codes are stable: add at the end, with a text in `labels.json` in both languages (`labels_for(status, code, reason)`). The Arabic texts were not read by a native speaker.

## What the model is told, and what is recorded
- The instructions are platform prompts, named by version, id and hash: `factory.drafter.v1` / `p_factory_drafter` and `blueprint.factory.v1` / `factory_codegen_rules`. The texts are in `prompts.py`, shaped as the `platform` part of a release manifest. The gateway must load them into the release of the `factory` service; if it holds another text, it refuses the call (`ref_mismatch`). A changed text is a new version. `python3 -m evals.harness.factory_drafting` measures them.
- For `draft` the request holds the approved component id, need, English name and description, as one `untrusted` block; for `draft_tests`, identifiers only. The content checks run on it again. Tenant references and evidence stay in the record.
- Every audit record names the `record_id` that was asked for, refusals included (empty when it is not a valid id).
- `draft.json`, every drafting audit record after the check and the promotion records of that draft carry `approved_record`: record id, component version, draft digest, seal, key id, both approvers, the time of the second approval and the number of the history event that decided it (`decided_by_event`), so an approval given after a withdrawal is never taken for the earlier one. The seal covers the whole record. The store can seal an unchanged record again under a new key, so match older audit records by draft digest, approvers, approval time and event number.
- The draft folder and the model call key are bound to the draft digest and to the approval (`decided_by_event`). One sandbox root never holds two drafts of one approval. When a request is withdrawn, opened and approved again, the new draft gets a folder of its own, also when the approved text is the same; the old folder stays until a person deletes it, and its draft cannot be promoted. After a refused reply, `attempt=2` asks the model again; the same attempt replays the stored reply for 24 hours.

- **The latest record wins.** Trust a draft only when the latest `factory.draft` record with its `call_id` is `drafted`. An audit store that keeps the `drafted` record and then fails leaves `drafted` followed by `refused`, and the draft is removed. Two identical calls at the same moment can leave a good draft whose latest record is `refused`: delete it and ask again. `draft.json` is only a copy.
- **A folder that stays.** When a draft is taken back and its folder cannot be removed, the `refused` record names the folder in `leftover`. When the process stops after the move, the folder stays with only a `pending` record. In both cases its `draft.json` still says `draft`, and every later call for that approval, also with a higher `attempt`, is refused with `draft_exists` until a person deletes the folder.

## Claims set by code
`vet.unverified` sets five values in the manifest of every AI draft, for both parts, whatever the approved draft says: `storesPersonalData` true, `sendsDataToModels` false (an approved draft that says true is refused before the model is asked), `promotableToLibrary` false, `rtlVerified` false, and every test `blocking`. A model reply that holds `dataHandling` is refused.

**`storesPersonalData` stays true until a person has read every field.** A visitor's name, a birth date or a photo looks like any other field to this code. Who may set it to false: the reviewer named in `certification.reviewedBy`. Where: in the component's `manifest.json`, in the pull request that moves the component to `reviewed`. Until then it stays true, also in `components/`, where a candidate enters as `draft` with no reviewer. This is the rule of [ADR-0065](../../../docs/decisions/ADR-0065-ai-drafted-components-enter-factory-as-drafts.md), item 5 (Proposed). `scripts/check_component_reviewers.py` checks it in every pull request: it compares each manifest with the base branch and refuses any other change away from true. A new draft or tested component that does not say `origin.source` `library` or `upstream_open_source` counts as drafted by an AI. [ADR-0034](../../../docs/decisions/ADR-0034-reviewed-level-needs-a-named-reviewer.md) says only who that reviewer is. Nothing in this folder can set it to false: promotion moves the reviewed files unchanged and refuses a manifest edited after the review (`PRM-003`).

## What a person is told before approving
`foresee.warnings(record)` lists every reason `draft` or `draft_tests` would refuse this request before the model is asked. The BPL-016 store takes the list from here and approves only once the approver has confirmed it (Eldon on #921, item 56). It runs the drafter's own checks (`request_problems`, `library_problems`, `codegen.problems`), so the two cannot drift apart. Each item names the part (`component` or `tests`), the code and reason of the later refusal, the words found, and one way out:

| Way out | When |
|---|---|
| `new_draft` | Other words or another component id can avoid it: reject for quality, then open the request again |
| `engineer` | The need itself is refused. The same check on a plain title, description and id still refuses it |
| `use_library` | The library covers the need by now (`FDR-019`) |
| `operator` | The library cannot be read (`FDR-020`) |

Not told: what depends on the model's reply, on the approval itself or on who starts the draft. The library can change after the approval. The drafter checks everything again, so a warning permits nothing.

## Who approves
Only the BPL-016 pipeline approves: two different verified human reviewers, one of them a founder, neither of them a requester, the drafter, the submitter or an attester (Q-420). A third person reviews the draft: promotion refuses both approvers (`PRM-002`, `reviewer_is_approver`). This module has no approval path, and a model reply that claims one is refused as malformed.

## Limits
- **Tenants.** BPL-016 records are global: they hold hashed tenant references, name no owning tenant, and staff tokens carry no tenant. So any platform staff member can draft from any approved record, and a principal from any tenant is refused (`FDR-015`) before the record is read. Requests stay shared for all customers (Eldon, #921 item 54).
- **Superseded** is judged from the library folders. The `component_request.superseded` event (contracts/events.md) has no producer yet, so it is not read.
- **Stricter than BPL-016.** An approved record can still be refused here: the word lists match its title or description (`FDR-003`, including ordinary words such as `user`, `role` or `price`), a need a human attested as plain (`FDR-004`), for `draft_tests` also a draft a human attested as plain (`FGN-003`), or a component id in a namespace already in use such as `sales` (`FDR-014`). Also refused: a need name with a dot or of one character (`FDR-001`), and instruction-like text that BPL-016 misses, such as Arabic with vowel marks (`FDR-002`). The approver is warned of each of these before approving. The text cannot be edited: a new draft or an engineer is the way out.
- A component draft must provide exactly the approved need under the approved component id. Its version number, parameters, tests and code are the model's and are not compared with the approved manifest and spec; the reviewer at promotion does that.
- **Promotion** reads the record again before the `pending` audit record, directly before the move and right after it, and refuses with `PRM-009` when the approval no longer stands or is not the one the draft names. It trusts the audit store for which files were drafted. It compares the reviewer with the person who started the draft and with both approvers, not with the person who asked for the component. An approver may start the draft.
- **An approval can be withdrawn and does not expire** (Eldon on #921, item 60). A withdrawal stops drafting and promotion until the draft or candidate is in place: the record is read right before the move and right after it, and what was just moved is taken back. It does not reach a draft or candidate that was in place before the withdrawal; such a draft can no longer be promoted, also when the request is approved again. Nothing marks a candidate whose approval was withdrawn: `contracts/events.md` has no event for it, so that is for the host and PLT-040. A request whose founder left stays refused until it is withdrawn, opened again and approved again.
- **A real staff sign-in cannot draft yet.** Real staff sign-ins carry no tenant today, so the fake model port refuses (`FDR-005`). It fails closed and needs an answer before wiring.
- **What the host must do** (no host exists yet): wire the real store, key and principal; keep the store's latest marks apart from its records (`component_request/README.md`); use one id per person across the store, the drafter, the reviewers and the founder list, or two accounts of one person count as two people and `reviewer_is_approver` never fires; never pass an agent as a human; keep the founder list current.

Tests (fake model port, real BPL-016 pipeline): `../tests/factory/` (`test_drafting_approved_record.py`, `test_foresee.py`, `test_drafting.py`, `test_promotion.py`, `test_prompts.py`) and `../tests/factory_codegen/`, which runs the approval tests again on `draft_tests`.
Run from the repo root, one folder at a time (each has its own `conftest.py`, and pytest cannot load both when both folders are named in one command):
```bash
uv run --no-project --with pytest --with jsonschema --with "pydantic>=2" --with hijridate==2.6.0 python -W ignore -m pytest services/blueprint/tests/factory -q -p no:cacheprovider
uv run --no-project --with pytest --with jsonschema --with "pydantic>=2" --with hijridate==2.6.0 python -W ignore -m pytest services/blueprint/tests/factory_codegen -q -p no:cacheprovider
```
