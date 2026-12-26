# factory/codegen (BPL-017)

AI drafts component **tests and translations** from a sealed, human-approved component request (BPL-016). Agents draft, humans approve ([ADR-0048](../../../../docs/decisions/ADR-0048-agent-authority-propose-not-act.md)). Tier 3: the output is generated code from untrusted input.

```python
from factory.codegen import generate
res = generate(requests, request_id, model_port, caller, out_dir, log)   # Result: status drafted | refused, code FGN-xxx
```

## Rules
- **Gate first, model second.** `source` must be the real `ComponentRequests` store (a look-alike object is refused, `FGN-001`) and `requests.get()` must return an approved record (seal and digest checked there; this module never recomputes them); the gate re-checks status, the human decision, that two different people approved (Q-420), the draft digest, configurable kind, allow-listed artifacts and permissions, proven-plain class (or a human attestation, never for a money field) and scope words, that the manifest holds only the drafted and fixed keys with certification exactly `{"level": "draft", "touchesLedgerOrTax": false}`, and that every identifier sent to the model is a plain identifier, never a number or personal data, with test paths under `tests/` (`FGN-014`). Any failure refuses with no model call.
- **Never ledger, tax, e-invoicing, payroll or audit.** Refused at the gate (stored draft) and again on the generated text (`FGN-002`, `FGN-009`).
- **Model only through the contract.** `model_port.complete(request)` speaks `contracts/model-call.md` 0.3.0 (tier `mid`, purpose `build`). No provider SDK, key or model name here. Tests use the PLT-026 fake (`services/operate/runtime/model_call_fake.py`). A refusal, a crash, a reply with tool calls or a wrong `call_id` is a refused result (`FGN-004`, `FGN-005`).
- **Prompt-injection defence.** Instructions are a platform block by reference. The only request-derived content is one `untrusted` block, flagged `pd_none` because the gate has checked it holds identifiers only, of identifiers (capability ids, field names, i18n keys, test ids and paths, role ids): no names, descriptions or summaries. The reply is untrusted: closed JSON `{"files": [{path, content}]}`, never repaired; `translations.json` must hold exactly `ar` and `en`, each with exactly the declared i18n keys; paths on an allow-list (`tests/<declared>.py`, `translations.json`, `loader.py`, `__init__.py`, `tests/__init__.py`); control and bidi characters, injection phrases, personal data and secrets refused (`FGN-008`).
- **The model never writes the manifest.** `manifest.json` is copied from the approved draft (level `draft`).
- **Static analysis before anything is kept** (SEC-010 `analyse_component`); a HIGH issue removes the folder (`FGN-010`). Output goes to a new folder only; a folder that appears during the model call is refused (`FGN-013`) and never removed.
- **Nothing generated is run here.** Level stays `draft`. Running its tests is `factory.check(..., run_tests=True, trusted_source=True)` (logical sandbox; OS sandbox INF-014 and a named reviewer, ADR-0034, for anything higher).
- **Review is still owed.** `Result.requires_human_review` is always true for a drafted candidate: it means a named reviewer (ADR-0034) must read every file before anything is run or trusted. It never records that a review happened. (`factory.check(..., trusted_source=True)` is a bare boolean the caller sets; it is the caller's statement that this review happened.)
- **Logged and traceable.** One record per outcome to `log`: request id, call id, meter event id, code, file-set hash. Never prompt or generated text. Metering is the gateway's (`meter.ai_usage`).

## Limits (be blunt)
The text scans are a backstop, not a proof: a determined model can write unsafe code the analyser misses (see `../analysis/README.md`). The control is the human reviewer plus the OS sandbox. `injection()` also refuses benign code that contains words such as `execute` or a URL; a refused draft can be retried (`attempt=2`).

Codes `FGN-001..014` in `codes.py` (stable, never renumber).

Run: `cd services && uv run --no-project --with pytest --with jsonschema --with "pydantic>=2" --with hijridate==2.6.0 python -W ignore -m pytest blueprint/tests/factory_codegen -q -p no:cacheprovider`
