# ADR-0162: Saved document templates and the check before a tax invoice is printed

Status: Proposed
Owner: eldon
Approved by: pending

## Context
WEB-009 has a settings screen for branded documents that saves into a fake port, and a card that shows a verdict on a made-up buyer. Two things are missing: the settings have to be kept, and a branded standard tax invoice must not be printed when the buyer's VAT number is missing or invalid (asked for in #678, where both founders decided to keep refusing a standard invoice without that number, Eldon "until an accountant confirms otherwise": [Eldon](https://github.com/EldonsLogic/Orrery/pull/678#issuecomment-7580190246), [partner](https://github.com/EldonsLogic/Orrery/pull/678#issuecomment-7581707593), 2026-12-10).

The source to show the accountant: ZATCA, Guideline for Tax Invoicing and Records under VAT Provisions, v3, section 4.2.3 "Customer Details", p. 18 (https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/Guideline-for-Tax-Invoicing-and-Records-under-VAT-Provisions.pdf). Read by the partner side on 2026-12-26 for the review of #1066, not read again on Eldon's side, UNVERIFIED: it asks for the buyer's VAT number, and for a buyer who is not registered for VAT another identifier instead (TIN, commercial register and others). If that holds, the check refuses lawful standard invoices to such buyers. The rule stays as decided.

[ADR-0014](ADR-0014-theming-and-tenant-branding.md) puts branding into the company's Blueprint and rejects "branding as separate settings outside the Blueprint", because that loses versions, preview and audit. The Blueprint store that would keep a changed Blueprint is not built: `services/operate/change` has a port for it and nothing behind the port. So either the settings wait for that store, or they get a home that keeps what ADR-0014 asks for and can be moved.

## Decision
1. **A record in the Blueprint's shape, with one gap.** The saved settings are `branding.documentHeader` of the Blueprint contract and an optional `assetRef` for a logo that only the documents use. Nothing else about branding is stored here. When the Blueprint store exists, each saved version becomes a Blueprint revision and this table goes. For `documentHeader` that works as it stands. The Blueprint contract has no field for the document logo (`branding.logo` holds only `onLight`, `onDark` and `deriveDark`, and other keys are refused), so it needs one before a version with such a logo can move. No version has one today, because every logo id is refused (item 4). Until the store exists, a company without a saved version uses what its Blueprint says.
2. **Versions and audit, as ADR-0014 asks.** Every save is a new row; no row is ever changed. A save names the version it was made from and is refused when somebody else saved in between. The row and its `branding.changed` event are written in one transaction and the event waits there for the relay of PLT-038.
3. **Who.** Every member of the company reads. Only a role with `isAdmin` in the live Blueprint changes them, the rule the Blueprint contract has for branding. The owner is such a role in every Blueprint; a role called "admin" gets nothing from its name. Company, person and roles come from the verified session and the gateway host.
4. **The logo is a reference.** The browser sends an id. Type (PNG or JPEG), size (2 MiB, 64 to 4096 pixels a side) and the result of the safety check come from the company's asset record. No asset service exists yet, so today every logo id is refused and documents keep the logo of Settings > Branding.
5. **One door to a tax invoice print.** `print_invoice(invoice, pack_of, render)` checks a copy of the invoice and hands that same copy to the renderer, or raises. It reads the type from `invoice_type`, and only when `invoice_type_source` says that the document states it, the country from the seller and the number from the buyer, and applies `tax.vatNumberPattern` of the country pack. No title, label or name counts and no tax is worked out. A type that is not stated, a type that a reader worked out from other data (the engine's reader says "simplified" for a sale at the till and for a buyer without data), a country without a ready layout and a rule that cannot be read refuse as well. Open today: Saudi Arabia. The UAE opens with CMP-046.
6. **The answer of the check is no permission.** The route `POST /v1/documents/print-check` tells a person what the check says now. Whatever prints runs the check itself, on the data it prints.
7. **Off until the switch-on list is done:** a verified session and the gateway host in front of the routes; the live Blueprint, the invoice read under the person's rights and the country packs behind the ports; the relay running for every company, with dead letters and the report that its check R-OUTBOX reads (PLT-038; today a refused event waits and is sent again at a later run); a backup of the file; the security review of this ADR. The store is one SQLite file on one host. A second host needs Postgres first.

## Questions for the founders
- **A table until the Blueprint store exists?** Recommended: yes. The rejected option in ADR-0014 failed on versions, preview and audit; this record has versions and audit, the screen shows the preview before a save, and the table is marked as temporary. `documentHeader` has the contract's shape and can move as it is; the document logo has no Blueprint field yet and needs one first. Waiting would leave the screen without saving. The routes stay off until the list in item 7 is done.
  Answered by both founders on 2026-12-26: a temporary table until the Blueprint store exists. Eldon was shown "Template settings get temporary storage for now." and answered "Yes to all 8" ([comment, row 7](https://github.com/EldonsLogic/Orrery/issues/950#issuecomment-8106280903)). The partner was shown "template settings get temporary storage" with yes recommended and answered "yes for all as recommended" ([comment, card 30](https://github.com/EldonsLogic/Orrery/pull/1066#issuecomment-8106139936)).
- **A UAE buyer who is not registered for VAT.** ADR-0142 records on the invoice whether the buyer is registered. Recommended: when that field says "no", a UAE tax invoice may be printed without a number, once CMP-046 has opened the layout. Open, no answer from either founder: it is a tax question. Until answered every UAE invoice is refused.
- **A simplified Saudi invoice.** Whether the check has to look at the buyer of one, and up to which amount a business customer may get one: Q-996 and Q-997 in [open-questions](../open-questions.md). On 2026-12-26 both founders decided that the two questions go to a tax adviser ([Eldon](https://github.com/EldonsLogic/Orrery/issues/950#issuecomment-8106280903), [partner](https://github.com/EldonsLogic/Orrery/pull/1066#issuecomment-8106139936)); both stay open. Until answered a simplified invoice passes only when the document states that type, and the routes are off.

## Alternatives rejected
- Waiting for the Blueprint store: the screen keeps losing what people type, and the print check has nothing to do with that store.
- One row per company that is overwritten: loses the history and lets the later of two people win without noticing.
- The browser sends type and size of the logo: a caller could state anything.
- The check looks at the words on the finished page: a label "VAT number" passes with no number behind it (found in #678).
- A number rule of our own next to the country pack: two rules that drift apart.
- The type as the engine's reader gives it: it is a guess unless the invoice's own field is filled in, and "simplified" is the answer that skips the check of the number (found in the review of #1066).

## Consequences
- The engine does not take these settings yet. Its branding input has no field for the logo position, the address switch and the footer, and [engine-adapter](../../contracts/engine-adapter.md) section 1 keeps branding out of the engine. That is a contract change with the partner; the PR names the fields.
- The engine's own print of an installed company does not run this check (partner's lane, CMP-068).
- The security review looks at: tenant binding and the order of the checks (`core.py`), the compare-and-set and the event in one transaction (`store.py`), the asset record as the only source about a logo (`settings.py`), the gate and its test that finds other callers (`print_gate.py`).

## Supersedes
None. Adds a temporary home to what ADR-0014 decided.
