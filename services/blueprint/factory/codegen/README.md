# factory/codegen (BPL-017)

What AI may write as the **tests and translations** of an approved component. Agents draft, humans approve ([ADR-0048](../../../../docs/decisions/ADR-0048-agent-authority-propose-not-act.md)). Tier 3: the output is generated code from untrusted input.

There is one way in, and it is the gate of [factory/drafting.py](../README.md):
```python
from factory.drafting import Drafter
out = Drafter(port, principal, sandbox_root, owner, audit, source).draft_tests(record_id, now, attempt=1)
```
`draft_tests` is the same call as `draft` with another `Part`: platform staff only, two approvals with one founder, the seal, the library, one model call, the static check, the audit records, the second read of the record, a new folder, and a third person who promotes. This folder adds two pure functions. It asks no model, reads no store and writes no file. `../../tests/factory_codegen/test_codegen_wired_behind_gate.py` fails when anything but `drafting.py` loads it.

## `block(record)`: before the model is asked (`gate.py`)
- **Closed shape.** Only drafted and fixed manifest keys, kind `configurable`, certification exactly `{"level": "draft", "touchesLedgerOrTax": false}`, no data to models (`FGN-001`, `FGN-002`).
- **Plain scope.** No ledger, tax, e-invoicing, payroll, audit, money or access word anywhere in the approved draft (`FGN-002`), no name of the engine (`FDR-003`), allow-listed artifact kinds and permission actions, no platform role. Every artifact and field is proven plain, when it was drafted and again by today's lists. A draft that a person only attested as plain is refused (`FGN-003`), because its manifest is kept. `draft` does not look at that attestation: it writes and checks fields of its own. Both refuse a need that a person only attested (`FDR-004`).
- **Identifiers only.** The model sees capability ids, entity and field names, i18n keys, test ids and paths, in one `untrusted` block. No names, descriptions, summaries, roles or actions. Free text, numbers and personal data are refused (`FGN-014`), which is what makes the block's `pd_none` flag true.

## `vet(record, text)`: before anything is kept (`parse.py`)
- **Closed reply.** `{"files": [{path, content}]}`, no key twice, never repaired (`FGN-006`). Paths: the declared tests, `translations.json`, and at most `loader.py`, `__init__.py` and `tests/__init__.py` (`FGN-007`). Every declared test and the translations must be there (`FGN-011`).
- **Translations.** Exactly `ar` and `en`, each with exactly the approved keys and a text for each.
- **Hostile text** (`FGN-008`): characters nobody sees, injection phrases, personal data, web addresses, secrets. A component draft passes the same check (`vet._no_hostile`); what it accepts and refuses is in the [factory README](../README.md). **Forbidden text** (`FGN-009`): the same words as above. Both also read the translations as decoded text, so an escape hides nothing.
- **The manifest is the approved one**, and the model never writes it. What nobody has checked is set by code, by the same function as for a component (`vet.unverified`): right-to-left not verified, stores personal data, not for the library, every test blocking. Who may change it, and where: [factory README](../README.md#claims-set-by-code).

Then `drafting.py` runs the static analysis (`FDR-013`). Nothing generated is run: that waits for INF-014.

## Limits
The text checks are a backstop, not a proof: a determined model can write unsafe code the analyser misses (see `../analysis/README.md`). The control is the person who reads every file at promotion, plus the OS sandbox later. The checks also refuse ordinary code: a test with a variable called `user`, `role` or `price`, the word `execute`, or a web address. Ask again with a higher `attempt`, or write that test by hand.

Codes `FGN-001` to `FGN-014` in `codes.py`; five are retired and stay unused. Texts in `../labels.json`.
Tests: `../../tests/factory_codegen/`, run as in the [factory README](../README.md).
