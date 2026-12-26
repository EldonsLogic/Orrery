# Document templates and the check before printing

Version: 0.1.0
Status: draft
Owner: eldon

HTTP routes of Settings > Document templates (WEB-009). Decision: [ADR-0162](../docs/decisions/ADR-0162-saved-document-templates-and-the-print-gate.md) (Proposed). Consumer: `web/app/src/settings/documents/httpPort.ts`. Producer: `services/operate/doctemplates/`. Shapes: [document-templates.schema.json](document-templates.schema.json), examples `examples/document-templates-*.json`, checked against the producer by `services/operate/tests/doctemplates/test_document_templates_contract.py`.

## 1. Common rules
- Same-origin, behind the gateway. The browser sends its session cookie only. The company, the person and the roles come from the session verified on every call and from the gateway host, never from the body, path or query.
- `Sec-Fetch-Site` must be `same-origin` or `none`; a POST also needs an `Origin` equal to the company's own address, and `Content-Type: application/json`. Other methods and paths, and every route while the server setting is off, are 404. A query parameter, an unknown, missing or doubled key and a body over 4 KiB are `bad_request`.
- Every member of the company may read the settings. Only a person with a role that has `isAdmin` in the company's live Blueprint may save them.
- Limits: 60 reads and checks and 10 saves per person and minute, 600 calls and 60 saves per company and minute (proposed).
- An error is `{"code": "<CODE>"}`, never server text.

| HTTP | Code | When |
|---|---|---|
| 400, 415 | `bad_request` | a body, header or query this contract does not allow |
| 401 | `denied` | no valid session, or a session of another company than the host's |
| 403 | `denied` | the browser headers name another site |
| 403 | `DTP-001` | the person's roles may not change the settings |
| 409 | `DTP-002` | somebody else saved since `expectedVersion` was read; nothing was saved |
| 422 | `DTP-003` | a setting is not allowed, most often the footer text; nothing was saved |
| 422 | `DTP-004` | the logo is not one of the company's, or its safety check has not passed; nothing was saved |
| 422 | `DTP-005` | the logo is not a PNG or JPEG, is over 2 MiB, or has a side under 64 or over 4096 pixels; nothing was saved |
| 503 | `DTP-006` | the settings, the invoice or a rule cannot be read now; nothing was saved |
| 403 | `DTP-007` | the invoice does not exist, or the person may not read it (one answer for both) |
| 429 | `rate_limited` | over a limit; `Retry-After` in seconds |
| 500 | `other` | anything else |

## 2. `GET /v1/settings/document-templates`
200: `{"version", "mayChange", "settings"}`. `version` 0 means nothing was saved yet, and `settings` is what the company's Blueprint says. `mayChange` is this person's right at this moment; the save checks it again.

`settings.documentHeader` has the shape of `branding.documentHeader` in the [Blueprint](blueprint.schema.json), with every key stated; `footerText` is left out when there is none, and otherwise has Arabic and English, each one visible line of 1 to 200 characters (Unicode code points, as JSON Schema counts). A reader that finds a stored footer wrong still shows the settings and marks the footer. `settings.logoAssetId` is the id of a logo that only the documents use, or null for the logo of Settings > Branding. The parts of a document that law or the locked layout fixes are not settings.

A footer line holds no character that hides or turns text: no control, direction, private-use or unassigned character, no line or paragraph separator, and nothing else that Unicode draws as nothing (`Default_Ignorable_Code_Point`). Two of those are part of ordinary text and pass in their place only: U+FE0E or U+FE0F directly behind a symbol (☎️, ❤️), and U+034F between two Arabic vowel marks. The server and the screen run the same cases, [document-templates-conformance.json](document-templates-conformance.json).

A footer is plain text that a person typed, and `<`, `&` and quotes are allowed in it. Whatever prints it, on a page, in a PDF or in an email, escapes it as text for the format it writes and never takes it as markup.

## 3. `POST /v1/settings/document-templates`
Body: `{"expectedVersion", "settings"}`, `settings` as in section 2. 200: the saved state, as in section 2, with `version` one higher. The save is refused (`DTP-002`) when `expectedVersion` is not the saved version. Two exceptions change nothing and answer with the saved state: the same settings as saved, and the same save sent again by the same person because its answer was lost.

The type, size and check result of a logo come from the company's asset record. A body that states them is refused.

Every saved version writes one `branding.changed` event ([events.md](events.md)) in the same transaction, with `data` = `reason_code` `document_templates_saved`, `version`, `before_sha256`, `after_sha256` and `changed` (names of settings). A refused save of a person without the right, and a session on another company's address, write `permission.denied`. No event holds the footer text.

## 4. `POST /v1/documents/print-check`
Body: `{"invoiceId"}`, 1 to 140 characters. The invoice is read with the person's own rights. 200: `{"invoiceId", "allowed", "code"}`. Nothing is printed or stored.

| `code` | `allowed` | Meaning |
|---|---|---|
| `ok` | true | a standard tax invoice whose buyer VAT number matches the rule of the seller's country pack (`tax.vatNumberPattern`) |
| `not_needed` | true | the document states that it is a simplified invoice |
| `missing` | false | a standard tax invoice without the buyer's VAT number |
| `invalid` | false | a standard tax invoice whose buyer VAT number does not match |
| `type_unknown` | false | the document does not state whether it is standard or simplified, or the type was worked out from other data |
| `country_closed` | false | no branded tax invoice is open for the seller's country (open today: Saudi Arabia) |
| `unavailable` | false | the country's rule cannot be read |

The kind of invoice is its own field `invoice_type`, and it counts only when the document states it. A title, a label or a name on the invoice decides nothing.

**What the invoice read passes.** The read behind this route, and any job that runs the check, gives the invoice in the renderers' shape with one field more, `invoice_type_source`:
- `stated`: the type field of the document itself says `standard` or `simplified`, set by a person or by the system that issued the invoice. Only this value lets the type count.
- `inferred`: the type was worked out from other data or filled in as a default, for example "simplified" for a sale at the till, or for an invoice without a number and an address of the buyer. That is also what a business customer looks like whose data nobody filled in. Refused as `type_unknown`.
- Left out, or any other value: refused as `type_unknown`. A read that cannot tell leaves the type out.

The engine's reader (`sales_invoice_to_zatca_dict` in `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`) always gives a type and no source, so everything it reads is refused today. It has to pass `stated` when `custom_zatca_invoice_type` on the invoice says `standard` or `simplified`, and `inferred` otherwise. Nothing in this repo creates that field on an invoice yet; until it exists and is filled in, no invoice of the engine passes this check.

A stated simplified invoice passes without a look at the buyer. Whether it needs one, and up to which amount a business customer may get one, is a tax question and open (Q-996, Q-997); this contract sets no rule for it.

Whatever prints a branded tax invoice runs the same check on the data it prints, at that moment; an earlier answer of this route is no permission.

## Changelog
- 0.1.0: first version.
