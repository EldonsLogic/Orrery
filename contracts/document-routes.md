# Customer document routes

Version: 0.1.0
Status: draft
Owner: eldon (written by the partner's side, approved by Eldon at the end: ADR-0145 founder question 3)

One read-only HTTP route that gives a signed-in customer user a payment receipt or a customer statement as a PDF, read in the engine as that user's shadow user. Decision: [ADR-0145](../docs/decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md) (Accepted); where this file and the ADR differ, the ADR holds. Producer: the edge gateway handler (`services/gateway`, ERP-025 slice 7e) and one engine method (slices 7b and 7c). Consumer: the document screen (Eldon's lane, not built). The route is off (section 5). Values marked (P) are proposed in ADR-0145 or here and may change by a patch of this file once measured; nothing else changes without an ADR.

## 1. Route and body
- `POST /v1/documents/pdf`, read effect (ADR-0069 3.3: no intent record, no `Idempotency-Key`). Any other method on the path, `OPTIONS` included, is the gateway's own 404. Any query string is refused. No CORS headers.
- Browser headers: `Sec-Fetch-Site` equal to `same-origin` or `none` (missing is refused) and `Origin` equal to the tenant origin. The browser sends only its session cookie; tenant, user and roles come from the verified session and the host, never from the body.
- `Content-Type: application/json`, body at most 1 KiB (P), one JSON object, UTF-8, no repeated key, every value a string, exactly the keys of its kind:
  - `{"kind": "payment_receipt", "recordId": ID}`
  - `{"kind": "customer_statement", "customerId": ID, "from": DAY, "to": DAY}`, plus `companyId` (ID) when the caller names one. 7c decides how it helps choose the receivable account; the chosen account's company must equal it, else the one 404 (the reader's rule).
- `ID`: text the reader's rule (`document_text.clean_text`) takes unchanged: 1 to 140 characters (`MAX_TEXT`), no leading or trailing white space, no control, invisible or bidi character, within its combining-mark limit. Whether the ids the screens hold are the engine's record names is 7c's (ADR-0126 item 9); 7c may narrow `ID` by a patch.
- `DAY`: `^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$` and a real calendar day. `from` is not after `to`; `to` is not after today in the tenant's time zone; `from` is not before the same day ten years before today (29 February counts as 28 February); `from` to `to`, both counted, is at most 366 days (P). The gateway checks all of this; the engine checks format and order again.
- Any other `kind` is refused, `tax_invoice` by name (ADR-0145 2.3).

## 2. Who may call
Order in the gateway; the first failure answers, and nothing reaches the engine before step 8:
1. Route on, path, method (section 5); the gateway core's caps (ADR-0069 section 4). 2. No query string; no `X-Act-As` header from the caller (refused, never forwarded); `Sec-Fetch-Site`; `Origin`. 3. Tenant from the host, customer token, active membership, current session version (ADR-0069 3.1). 4. Rate limit, keyed by the verified identity. 5. Content type, size, JSON, keys, `kind`, formats, dates. 6. The route right (below), read authoritatively (ADR-0069 3.5). 7. The caller's `memberRef` from the same `assignment-read` answer (ADR-0087 section 3a), never computed or taken from the request; missing refuses. 8. Proof minted, engine called (section 4). 9. Hand-back checked (section 4). 10. Audit outcome committed (section 5). 11. Answer (section 3).

The route right is the caller's `read` in the role store on every entity the reader loads for the kind; each may come from a different role of the caller, as the engine also joins a user's roles. No new role action.

| Kind | Entities read in the engine | Role-store entity id today |
|---|---|---|
| `payment_receipt` | payment entry, company, customer (always: the gateway cannot see the party type) | `customer`; payment entry and company have none |
| `customer_statement` | receivable account, customer, company, ledger entries | `customer`, `general_ledger`; account and company have none |

An entity with no id cannot be granted, so today every request of both kinds is refused at step 6. The reviewed grant of ADR-0145 section 5 (Switch-on) adds the ids by a minor version of this file; until then the route refuses. A store fault, timeout or malformed answer at step 6 or 7 is `500 other`; a missing right or `memberRef` is the one 404.

## 3. Answers to the browser
**Success:** `200`, the PDF bytes as handed back, through the gateway's `own_content_type` path, with exactly these headers: `Content-Type: application/pdf`; `Content-Disposition: attachment; filename="receipt.pdf"` or `"statement.pdf"` by kind; `Cache-Control: no-store`; `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`; `Content-Security-Policy: default-src 'none'; sandbox`; `Cross-Origin-Resource-Policy: same-origin`; `Content-Length`. No `ETag`, no `Set-Cookie`, and no engine header of any kind (not even `Content-Language` or `Vary`).

**Refusal:** the gateway's one error form (`services/gateway/edge/errors.py`), with `Content-Type: application/json`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Retry-After` (our own whole seconds) on 429 and on `document_render_limit` only:
`{"status": "error", "error": {"code": "<code>", "message_key": "errors.<code>", "retryable": <bool>, "details": {}}, "audit_id": "aud_<ULID>"}`. `details` is empty in every refusal the handler makes; only the core's cap refusals carry `details.limit` (ADR-0069 section 4). No engine text, record value or request value is ever in a refusal. The shared web reader (`web/app/src/lib/liveData.ts`) reads only a top-level `code` and drops `Retry-After` outside 429, so the document screen needs its own reader or a change to the shared one (Eldon's lane).

| HTTP | Code | Retryable | When |
|---|---|---|---|
| 400 | `invalid_arguments` | no | the gateway core's caps on request target, headers, framing or body (ADR-0069 section 4), with `details.limit` |
| 400 | `document_request_invalid` | no | step 2 query string or a caller's `X-Act-As`; step 5 content type, size, JSON, keys, `ID`, `DAY` or date rules; also the reader's own |
| 400 | `document_kind_unsupported` | no | any kind but the two, `tax_invoice` by name; also the reader's own |
| 403 | `permission_denied` | no | steps 2 (`Sec-Fetch-Site`, `Origin`) and 3 (token, tenant, membership, session version, identity store unreachable) |
| 403 | `statement_rows_may_be_hidden` | no | reader; 7c's refusal for a hidden field of a ledger row uses the same code (ADR-0145 1.8) |
| 404 | `not_found` | no | route off, unknown path or method, `OPTIONS` (the gateway's own 404) |
| 404 | `document_not_available` | no | no `read` on a listed entity, an entity with no id, no `memberRef`; the engine answered 404 (any proof refusal); the reader's `document_not_available` (missing, not allowed, other company or tenant, disabled shadow user) |
| 422 | `statement_too_long`, `document_pdf_too_long`, `statement_account_not_receivable`, `statement_currency_unsupported` | no | reader, passed on unchanged |
| 422 | every `PaymentReceiptRefused` code: `receipt_not_posted`, `receipt_not_incoming`, `receipt_payer_not_customer`, `receipt_currency_conversion_unsupported`, `receipt_currency_unsupported`, `receipt_invalid`, `receipt_deductions_unsupported`, `receipt_taxes_unsupported`, `receipt_difference_unsupported`, `receipt_amounts_disagree`, `receipt_amount_not_positive`, `receipt_amount_off_grid`, `receipt_site_today_required`, `receipt_date_in_future` | no | `payment_receipt.py`, passed on unchanged |
| 422 | `unreviewed_arabic_label` | no | `document_labels.py`, passed on unchanged |
| 429 | `rate_limited` | yes | over a limit of section 5, or the core's in-flight cap (ADR-0069 section 4) |
| 503 | `document_render_limit` | yes | engine over a render limit or concurrency cap (ADR-0145 3.2, 3.3); no complete answer from the engine within the upstream limits (connect refused or over 2 s, reset, over 30 s) |
| 503 | `audit_unavailable` | yes | the gateway's audit spool refused, or the outcome record could not be committed (ADR-0069 section 7) |
| 503 | `engine_error` | yes | the core's memory reservation refused before the upstream call (ADR-0069 section 4; the core's existing code, not this route's) |
| 500 | `other` | no | every other engine code: `document_engine_unavailable`, `document_amount_inexact`, `document_pdf_failed`, `document_pdf_fetch_refused`, `document_pdf_unavailable`, `statement_balance_failed`, `statement_report_failed`, `statement_report_shape`, and the statement renderer's `statement_invalid`, `statement_amount_invalid`, `statement_party_not_customer`, `statement_document_type_unsupported`, `statement_foreign_entry`, `statement_cancelled_entry`, `statement_mixed_currency`, `statement_entry_outside_period`, `statement_entries_out_of_order`, `statement_total_disagrees`, `statement_balance_disagrees`, `statement_closing_balance_disagrees`; an error with no code (`LockedLayoutViolation`, any exception); a hand-back that breaks section 4; a role store, `assignment-read`, limiter, lease store or secret store fault |

The gateway core's own faults before the handler keep its `500 internal_error`; the screen treats it as `other`. The engine method itself maps every code in the `500 other` row, and any exception, to `other` before it answers (section 4). 7b keeps the engine-side lists in one table with a test that every code `document_reader.py`, `payment_receipt.py`, `customer_statement.py` and `document_labels.py` can raise is in exactly one row (ADR-0145 2.5). A new code goes to `other` until this file names it.

## 4. Between gateway and engine
**Request.** `POST /api/method/change_engine.api.endpoints.render_document_pdf_as_member` on the internal network, the site chosen by `Host` (the route guard refuses `X-Frappe-Site-Name`). Exactly these headers: `Host`, `Content-Type: application/json`, `Content-Length`, `X-Internal-Token`, `X-Act-As`. Nothing from the browser is forwarded (the handler does not use the gateway's request allow-list), no query string, no cookie.

**Engine body**, at most 4 KiB (P), written by the gateway as JSON with sorted keys, no spaces (`","` and `":"`), non-ASCII as `\uXXXX`:
- receipt `{"kind":"payment_receipt","name":<recordId>}`;
- statement `{"customer":<customerId>,"from_date":<from>,"kind":"customer_statement","to_date":<to>}`, with `"company":<companyId>` when given.
No `account`: 7c picks the receivable account inside the method, as the session user; when there is none, or more than one it cannot choose between, it answers `statement_account_not_receivable` (7c may add a code by a minor version). Until 7c's lease store exists the method refuses every request with `other` (ADR-0145 3.3); 7b's success tests hand in a test lease store from test code only. Until 7c's account mapping is merged the method refuses a statement with `document_kind_unsupported`. The hook reads only `kind` from the body (below); the method parses the digest-checked raw body again and refuses a non-string value or a key set other than these with `document_request_invalid`.

**`X-Act-As` (ADR-0145 1.2 to 1.4).** `P` is 14 items, each its UTF-8 bytes prefixed by their length as 4-byte big-endian unsigned, in this order and nothing else:

| # | Item | Format |
|---|---|---|
| 0 | version | `seshna.engine_act_as.v1` |
| 1 | key id | an `S09` key id of this site, `^[a-z0-9_-]{1,32}$` (P: no key id format is on record; 7b fixes it with the key loading) |
| 2 | principal kind | `human` |
| 3 | engine site name | the site `Host` resolves to, `^[A-Za-z0-9_.-]{1,128}$` (P: provisioning names the site directory by tenant, `tenant-provisioning.md` step 3; 7b confirms) |
| 4 | tenant id | the verified tenant claim, `^[A-Za-z0-9_]{1,64}$` (the gateway's `TENANT_ID_RE`, `services/gateway/metering.py`) |
| 5 | `memberRef` | `^m_[A-Za-z0-9]{8,64}$` (`engine-adapter/sync-members.schema.json`) |
| 6 | method | `render_document_pdf_as_member` |
| 7 | kind | the body's `kind` |
| 8 | body digest | SHA-256 of the exact body bytes, 64 lowercase hex |
| 9 | `audit_id` | the gateway request's `aud_` id (untrusted in the engine: logged only for an accepted proof) |
| 10 | `session_id` | the verified claim, `^[A-Za-z0-9_-]{1,64}$` (identity mints it with `secrets.token_urlsafe(16)`, `identity/service.py`) |
| 11, 12 | issued-at, expires-at | Unix seconds, `^(0\|[1-9][0-9]{0,11})$` |
| 13 | nonce | 16 random bytes, 32 lowercase hex |

The stamp `S` is HMAC-SHA256 under that key id's `S09` key over `P`. The header value is `v1.` followed by the base64url of `P` then `S`, without padding, at most 1 KiB. The hook runs ADR-0145 1.5 in its order: first the request (internal token, Guest, POST, `Content-Type: application/json`, no query string, body at most 4 KiB); then the proof (exactly one header, canonical base64url whose re-encoding gives the same text, exactly 14 items with no byte left before the last 32, each in its format, a known key id, `human`, the stamp compared in constant time); then site, tenant (the tenant id the engine holds for its site, 7b names where), method, body digest, the body's `kind` (UTF-8 JSON object, no repeated key, `kind` a string equal to item 7 and in `KINDS`), the times, and the nonce of 1.6. Any failure there is the 404 below; key faults past `kind` are the method's `document_request_invalid`. The gateway refuses to mint (`500 other`) when a field is not in its format. One fixed test vector (key, items, body, header) is written in 7b, beside the engine tests, and checked byte for byte by 7b and 7e.

**Hand-back.** The method builds its own response object for both answers, so the framework adds no `{"message": ...}` wrapper. That dispatch passes such an object through unchanged is UNVERIFIED for the engine image and is 7b's first test; if it fails, 7b stops and this file changes first.
- **Accepted:** status 200; `Content-Type: application/pdf` exactly; `X-Document-Entries` and `X-Document-Pages`, each once, `^(0|[1-9][0-9]{0,5})$`; body starts with `%PDF-`, at most 8 MiB (P). Entries are the statement's ledger entry rows (not opening, total or closing) and always `0` for a receipt; pages are the PDF's pages, at least 1. A PDF over 8 MiB is refused in the engine as `document_pdf_too_long`.
- **Refused after an accepted proof:** status 200; `Content-Type: application/json` (with `; charset=utf-8` or none); body exactly `{"code": "<code>"}`, at most 256 bytes; no `X-Document-*` header. The code is one of this closed list: `document_not_available`, `document_request_invalid`, `document_kind_unsupported`, `statement_rows_may_be_hidden`, the four 422 reader codes, the fourteen `receipt_*` codes and `unreviewed_arabic_label` of section 3, `document_render_limit`, `other`. The method answers `other` for every other code and any exception, and logs the original code as its outcome code (internal log only).
- **Proof refused** (hook, route guard): status 404, the route guard's bare `Not Found`. The gateway answers `404 document_not_available`. A wrong internal token looks the same; the route guard logs it.
- **Anything else is `500 other`** and nothing of it is passed on: another status; another media type or a parameter on `application/pdf`; any content encoding but identity; a missing, repeated or malformed count, a receipt with entries above 0, pages 0; no `%PDF-`; a body over its cap or shorter than `Content-Length`; JSON with another key, another shape or an unknown code; a refusal carrying `X-Document-*`; a `Set-Cookie` with a live session; more than 100 headers or 32 KiB of headers (ADR-0069 section 4). The gateway reads at most 8 MiB plus one byte and closes the connection there.

## 5. Audit, limits, switch, open items
- **Audit:** one ADR-0069 section 5 outcome record per request with a verified identity: tenant, user, `session_id`, route `documents_pdf`, `kind` (only after it passed step 5, else null), `request_digest` (keyed, 5.2), outcome code, `entries` and `pages` as handed back (null on a refusal), PDF bytes, render milliseconds measured by the gateway from sending the engine request to the last byte, `branding: neutral`. Never the record id, customer, company, dates, a figure, a name or a label. Calls with no verified identity follow ADR-0069 5.4. A failed audit write gives `503 audit_unavailable` and no bytes. The engine logs only the method, the outcome code and, for an accepted proof, `audit_id`; each refused proof raises the operations alert of ADR-0145 2.5.
- **Limits (P):** 10 PDFs per user per minute and 60 per hour, 60 per tenant per minute (SEC-009; a fault refuses). Engine: 2 renders per tenant and 4 per engine host at once, no queue; worker 20 s wall, 20 s CPU, 768 MB; statements over 500 entries refused before the report (ADR-0145 section 3). Gateway: upstream connect 2 s, total 30 s. Proof: `0 < expires-at - issued-at <= 30`, clock allowance 5 s. `Retry-After` on `document_render_limit`: 10 s.
- **Switch:** a server-side deployment setting of the gateway, off when missing, unreadable or any value but its one "on" value; off gives the gateway's `404 not_found` on every method. It stays off until ADR-0145 section 5's Switch-on list is met, for real customers including the outside security check and both founders' yes (ADR-0164 points 2 and 3).
- **Open:**
  1. How long the previous `S09` key id is still accepted after a rotation. OPEN, both founders decide (a card goes to both); nobody picks it here. The length must cover the time from the engine sites accepting the new key id until every gateway process mints with it, plus one proof's life (35 s with the allowance) and the clock allowance; whatever it is adds to the 90 days a copied key works when no leak is suspected, and a suspected leak drops both ids at once. 7b's key loading waits on it.
  2. Role-store entity ids for payment entry, company and account: the reviewed grant (ADR-0145 section 5, ADR-0039) adds them; until then section 2 refuses.
  3. `ID` and the record-id and account mapping: 7c (ADR-0126 item 9). The 8 MiB cap and the 500-entry cap: 7c confirms them on the engine image.
  4. Where the engine reads its own tenant id, the alert limiter's store, the lease store: 7b and 7c name them; until then they refuse.
  5. The screen's texts for each code: Eldon's lane (`web/`).

## 6. Contract tests
- **7b (engine):** the shared vector byte for byte; another user's receipt gives the one 404; each hook refusal answers 404 with no bytes: no or two `X-Act-As`, padded or non-canonical base64url, a trailing byte, an unknown key id, a site with no key, the public test key loaded as a real `S09`, another site or tenant, method, kind or body, a query string, an expired proof, `expires-at - issued-at` over 30 or not above 0, a proof used at `issued-at - 5` and replayed at `expires-at + 5`, a replay on a second engine process, Administrator or Guest as subject, a disabled shadow user, a non-Guest incoming user; a refused proof raises the alert, held-back alerts send their count at the end of the minute with no further refusal, and with the limiter's store down every alert is sent; after the request the user is Guest and only the nonce was committed; the method answers only the two hand-back forms, with no framework wrapper; every code is in exactly one row of the table; a shadow user holding System Manager cannot read another company's document.
- **7c (engine):** an over-cap statement refused before the report; a long statement of a customer the user may not read gives the 404, not `document_pdf_too_long`; a role hiding a top-level field of a ledger entry the statement reads gives `statement_rows_may_be_hidden`; a worker over its time limit answers `document_render_limit` and its process group is gone; the counts in the headers equal the rows printed and the PDF's pages; no engine word in the PDF's extracted text, decompressed streams or properties.
- **7e (gateway):** lacking `read` on any one listed entity refuses before a proof is minted, even while the shadow user still holds the role; `tax_invoice` refused by name; each step 5 refusal; a caller's `X-Act-As` refused at the edge and never forwarded; the engine body bytes for both kinds equal the vector's form; every "anything else" case of section 4 gives `500 other` with nothing passed on; an engine 404 gives `404 document_not_available`; success headers exactly as section 3, no `ETag`, the file name per kind; every refusal in the error form with empty `details`; another user's document, another company's and another tenant site's each give the one 404; the audit record holds none of the forbidden fields.
