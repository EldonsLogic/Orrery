# ADR-0145: A signed-in customer user opens a receipt or statement as a PDF, read as that user

Status: Proposed
Owner: partner
Approved by: pending. Needs Eldon's line-by-line review (Tier 3, ADR-0031) and a security review by a different model (RULES 42). Decision 4 is a coordinator's choice under delegation, to be confirmed by the partner.

Plan ID: ERP-025 (slice 7a, documents only).

## Context
ERP-025 slice 6 (PR #939, head `7bd41646`, not on main) built `render_document_for_user(kind, request)` and `render_document_pdf(html)` in `apps/engine/.../print_formats/document_reader.py`. The reader runs as the engine session's user. It refuses Guest (`_engine`, line 119), checks the engine's own permission on every record it loads, and gives one answer, `document_not_available`, for not found, not allowed, wrong company and Guest. It serves two kinds (`KINDS`, line 84): `payment_receipt` and `customer_statement`. Its docstring (lines 49-63) lists six duties for the caller, and nothing calls it yet. The slice 6 review (round 1, RULES 42 PASS for that head only) asked for this ADR before any route is built. It measured the PDF on one dev host, not the engine image: 1,000 entries took 17 s and 264 MB, 5,000 entries took 75 s and 1.0 GB.

**Who asks: already decided, not built at the gateway-to-engine hop.**
- **Decided.** ADR-0007 (Accepted) says the engine never authenticates customers (item 4). The gateway calls the engine as the member's shadow user with "one impersonation credential per tenant site, stored per site and rotated, usable only for that site's shadow users" (item 11). Tokens live minutes and every call checks a session version (item 10). Removing a member disables the shadow user (item 13). ADR-0069 section 3 (Proposed) gives the gateway's order: tenant from the host, `verify_customer_token`, membership and session version, a coarse route permission read from the role store (3.5), and handler input taken only from verified claims (3.8).
- **Built.** The identity service verifies a customer token (`services/control-plane/identity/service.py:187`, PLT-005 done). Its claims carry `subject`, `tenant`, `session_version` and a stable `session_id` (`tokens.py:53-72`). Inside the engine process, the adapter resolves a caller to the shadow user `mem_<digest>@shadow.internal.invalid` (`adapter/frappe_backend.py:407-410`). It refuses a missing, non-human, unknown or disabled user, never falls back to Administrator (`resolve_frappe_user`, lines 2478-2497) and runs a callback under `frappe.set_user` (`_execute_as_caller`, lines 2499-2525). Today only business writes use this path (`adapter/engine.py:544-575`). The adapter is built inside the engine bench (`adapter/harness.py:102`), not in the gateway.
- **Missing.**
  - (a) There is no gateway session. The edge refuses any `__Host-session` cookie (`services/gateway/edge/gateway.py:170-173`; README "Sessions"). Its request allow-list forwards no identity (`edge/headers.py:21-24`), and no live route may exist (PLT-030 and PLT-031, both todo).
  - (b) Over HTTP the engine accepts only the shared `X-Internal-Token` (`api/route_guard.py:80-100`, hook in `hooks.py:62-63`), and the request then runs as Guest (`api/endpoints.py:211`). So ADR-0007 item 11's per-site credential has no form on the wire, and the reader, correctly, refuses every such call.
  - (c) The `subject` to `memberRef` mapping (the opaque per-tenant id that names the shadow user, `contracts/engine-adapter.md:175`) is designed but not built. It lives only in the regional store's `member_binding`, and `assignment-read` looks it up from the verified token. "The gateway never supplies one" (ADR-0087 section 3a, SEC-024, Eldon, doing).
  - (d) Shadow users get Blueprint roles only after ERP-008 (todo).
  - (e) No other path carries a verified user to the engine either. The Tool API call service says its engine port "gets the caller's tenant and user, never a service identity", but that port is injected and reaches no network (`services/operate/toolapi/calls.py:7-10`). The records screens have no HTTP port, only a demo store (`web/app/src/records/index.ts`). The report routes read the metrics layer, not the engine (ADR-0126 item 2). `execute_action`'s session lookup is in-process, and no production code wires it (`adapter/engine.py:427, 450-451`; set only in tests). So the proof below is the first wire form of ADR-0007 item 11. It reuses the engine-side half that already exists.

**Branding.** ADR-0014 (Accepted) puts branding in one `branding` section of the tenant's Blueprint (`contracts/blueprint.schema.json:1551`), with `logo.onLight` as an `assetRef` (sha256, PNG, JPEG or SVG, 2 MiB at most, `sanitised: true`, lines 1536-1549) and `documentHeader`. The renderers already validate a branding argument (`InvoiceBranding`, `resolve_invoice_branding`, `print_formats/bilingual_tax_invoice.py:206-215, 274`). The engine has no copy of the Blueprint branding or of the asset bytes, so slice 6 prints neutral.

## Decision
### 1. Who asks: ADR-0007 item 11's per-site credential becomes a signed, single-use act-as proof
This is the wire form of an accepted decision, not a new identity. The person signs in only through the identity service, and roles come only from the tenant's role store and the shadow user's engine roles.
1. **Gateway, before minting.** The gateway runs ADR-0069 3.1 to 3.5 in order: tenant from the host, customer token verified for that tenant, membership active, session version current, and the route permission `documents.print` read authoritatively. Any failure refuses before the engine is called. It takes the caller's `memberRef` from that same authoritative `assignment-read` answer (ADR-0087 section 3a), never computes or accepts one itself, and refuses when it is missing.
2. **Proof contents.** The proof is an HMAC-SHA256 stamp with the encoding pattern of ADR-0091 item 4: the version string `seshna.engine_act_as.v1`, then each field as UTF-8 prefixed by its 4-byte big-endian length.
   - Fields: key id, engine site name, tenant id, `memberRef`, engine method name, document kind, the SHA-256 of the exact body bytes the gateway sends, the gateway `audit_id`, `session_id`, issued-at and expires-at (integer seconds), and a 128-bit random nonce.
   - It carries no role, no email, no person id and no engine user name.
   - Key: one per tenant site, 32 random bytes, kept in the ADR-0131 secret store, with a current and a previous key id for rotation (the `route_guard` two-token pattern). A key for site X never verifies on site Y.
3. **Transport.** The proof travels in one header, `X-Act-As`, on the internal network only, and only with the internal token. The gateway's request allow-list never forwards a caller's `X-Act-As`, and the edge refuses a request that carries one.
4. **Engine, before reading.** The check runs in the `before_request` path, beside `enforce_internal_only`, for this one method path only. It must run before dispatch: in Frappe 15.131.0 (source read locally, commit `60bcacf2`; the image's version is UNVERIFIED), `before_request` hooks run after the request's session is set (`app.py:242-246`), and `is_whitelisted` refuses a Guest call to a method that is not `allow_guest` (`__init__.py:894-899`). The method (`render_document_pdf_as_member`, added to `ADAPTER_METHODS` with its drift test) is never `allow_guest`, and it checks again that the user is the one the hook set. The check, in order:
   - internal token;
   - exactly one proof, key id known, stamp equal (constant-time comparison);
   - site and tenant equal to the request's resolved site;
   - method equal to itself;
   - body digest equal to the SHA-256 of the body it received;
   - kind in `KINDS`;
   - expires-at minus issued-at at most 30 s, and now inside the window with at most 5 s of clock skew;
   - nonce recorded once with a raw Redis `SET` with `NX` and `EX` (expiry plus skew), and only a true reply counts. Frappe's `cache().set_value` swallows a connection error and returns `None` (`utils/redis_wrapper.py:65-72`), so it must not be used here. A seen nonce, any other reply, or any error refuses.
   It then calls the existing `resolve_frappe_user` (exists, enabled, never Administrator or Guest) and runs the reader under `set_user`, restoring the previous user afterwards, as `_execute_as_caller` does. Every refusal on this path answers the same 404 as the route guard.
5. **Clocks, unlike ADR-0091.** ADR-0091 measures age with one process's monotonic clock. Here two processes are involved, so expiry uses wall-clock seconds with the 5 s skew above, and replay is stopped by the engine's nonce store, not by the window alone.
6. **Logout, revocation, disabled user.** A logged-out or revoked session fails the session-version check before any proof is minted (ADR-0007 item 10, ADR-0118). A removed or suspended member fails the membership check, and their shadow user is disabled (item 13), which `resolve_frappe_user` refuses. A role removed in the role store fails 3.5 even before the shadow user is re-synced. A proof minted just before a logout is bound to that one in-flight request, works once and expires within 30 s.
7. **Options considered.**
   - (A, chosen) The per-site signed proof above.
   - (B) Forward the customer token to the engine. The engine would have to verify identity and read membership, and the token is replayable for its whole lifetime and not bound to one document. Rejected.
   - (C) An engine API key per shadow user. ADR-0007 item 11 says shadow users have no API key. Rejected.
   - (D) A service account, or the internal token plus a user name in the body. This is a service account reading for a user, or identity taken from the caller. Rejected.
   - (E) Call the adapter in-process from the gateway. They are separate processes (`harness.py:102`). Rejected.

### 2. The route
1. **Method and path.** `POST /v1/documents/pdf`, with the body `{"kind": ..., ...}` holding exactly the reader's request keys for that kind (`_REQUEST_KEYS`, line 85). POST is used so that no record id, customer or date appears in the path, the query or a server log. The route reads only: ADR-0069 3.3 effect `read`, no intent record, and no `Idempotency-Key`. Like ADR-0126 item 4 (b), it needs `Sec-Fetch-Site` equal to `same-origin` or `none` and an `Origin` equal to the tenant origin. No query string, no CORS, and `OPTIONS` is 404.
2. **Kinds.** Only `payment_receipt` and `customer_statement`.
   - `tax_invoice` is refused by name until slice 8 closes the invoice adapter's unchecked card loads (`_load_doc_safe`).
   - Quotes, purchase orders and delivery notes have no reader and are refused.
   - A new kind needs a reader with slice 6's rules and an amendment to this ADR.
3. **Record references.** The record ids the screens send must not be engine naming-series names (ADR-0126 item 9). Slice 7c checks what the records screens show and, if needed, maps our record id to the engine name inside the engine method, as the session user.
4. **Success headers.** All are built by the gateway through the reviewed `own_content_type` path (`gateway.py:247-254`, filename at lines 235-236):
   - `Content-Type: application/pdf`;
   - `Content-Disposition: attachment; filename="receipt.pdf"` or `"statement.pdf"`, a fixed ASCII name per kind with no customer name, number or date;
   - `Cache-Control: no-store, private`, plus `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` (already `SECURITY_HEADERS`, `headers.py:30-32`);
   - `Content-Security-Policy: default-src 'none'; sandbox` and `Cross-Origin-Resource-Policy: same-origin` (new on this route);
   - no `ETag`, and no engine header (`headers.py` allow-list).
   These are gateway changes in 7e: today the edge adds an `ETag` to every success (`gateway.py:240-241`), and the CSP and CORP headers are not in `SECURITY_HEADERS`.
5. **One answer for "not found" and "not allowed".** The gateway sends one fixed status, code and body, `404 {"code": "document_not_available"}`, for a record that is missing, not allowed, in another company or tenant, for a disabled member and for any proof refusal. The other refusals have stable codes after the permission checks:
   - `document_draft`, `document_cancelled`, `statement_too_long_for_pdf`, `document_request_invalid`;
   - `document_render_limit` (503, retryable);
   - anything else is `500 other`, with no engine text.
   Time differences between "missing" and "not allowed" are not evened out here (section 5).
6. **Audit.** There is one record per request under ADR-0069 section 5. It holds the verified tenant, user, `session_id`, route template and kind, and a keyed digest of the request body (5.2), never the record id, customer or dates. It also records the outcome code, entry count, page count, PDF bytes, render milliseconds, and whether the branding was the tenant's or neutral. No figure, name or label is recorded. The engine logs nothing more than the method, outcome code and `audit_id`.
7. **Rate limits.** SEC-009 limiter, keyed by verified identity only. Proposed: 10 PDFs per user per minute and 60 per hour, 60 per tenant per minute. Over the limit gives 429 with our `Retry-After`. A limiter fault refuses.

### 3. Limits
1. **Refuse before rendering.** For a PDF the reader counts statement entries right after `_report_rows` and refuses more than the PDF cap (`statement_too_long_for_pdf`) before loading cards or building HTML. Today it counts after the HTML is built (`_line_rows`).
   - The cap starts at 500 entries, below slice 6's 1,000, until the render is measured on the engine image.
   - ADR-0069 section 4 caps an upstream call at 30 s and an `own_content_type` body at 25 MiB. The margin under 30 s is UNVERIFIED until that measurement.
2. **Worker.** `render_document_pdf` runs in a child process, never in the web worker. Limits: wall time 20 s, CPU 20 s, address space 768 MB (all proposed; the memory figure must be confirmed on the image). No network, and the existing data-only URL fetcher. Its only input is HTML from this reader, and its output is checked to start with `%PDF-`. A limit hit kills the child and answers `document_render_limit`.
3. **Concurrency.** At most 2 renders at once per tenant and 4 per engine host (proposed). Over that gives `document_render_limit` with `Retry-After` straight away, with no queue.
4. **What the user sees.** For a statement over the cap, the screen shows, in Arabic and English, that the statement is too long for one PDF and asks for a shorter period. The screen maps the code to its own text (Eldon's lane). A busy or timed-out render shows "try again shortly".
5. **Later.** A background job with a download link (asynchronous) is not decided here.

### 4. Branding
**Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, the tenant's one Blueprint branding. The partner confirms or changes it in the morning.**
1. **Source.** The applied Blueprint's `branding`, one per tenant and the same for all of its companies. Values used:
   - `displayName` (ar, en);
   - `logo.onLight` (paper is white);
   - `documentHeader.showLogo`, `logoPosition`, `showAddress` and `footerText`;
   - `primaryColour`, only when `documentHeader.accentOnDocuments` is true and it passes the existing contrast check.
   These map to `InvoiceBranding` (`display_name`, `logo_data_uri`, `primary_color`). Legally required layout wins (ADR-0014).
2. **How it reaches the engine.** On apply, the engine side writes one per-site record of resolved document branding, with the logo as bytes, its sha256 and its media type. The engine method reads it as the server, never from the request. Branding is never a request field.
3. **Logo checks**, at write time and again at render time:
   - media type PNG or JPEG only on documents (an SVG logo prints neutral until a raster copy exists);
   - magic bytes match the media type;
   - sha256 equals the asset record's;
   - 512 KiB at most and 4096 px a side;
   - the image decodes;
   - embedded only as a `data:` URI. The fetcher refuses every other URL, so there is no remote fetch.
4. **Neutral when missing or bad.** A missing record or a failed check prints neutral (`branding=None`). The audit entry records `branding: neutral`, and a failed check raises an operations alert. A document is never refused for branding.
5. **Until the record exists,** documents stay neutral, as now. The logo bytes come from ADR-0014's asset pipeline (BRD-007, Eldon, done) and per-tenant brand asset storage (PLT-017, partner, todo). The engine-side writer on apply is the partner's (slice 7f).
6. **Options considered.** (A, chosen) The tenant's one Blueprint branding. (B) Branding per company: there is no source, and it needs a Blueprint change and its own ADR. (C) The gateway passes branding in the request: branding would become caller input to the engine.

### 5. Fails closed, and what is not decided
**Fails closed:**
- no verified session or membership;
- route permission unreadable;
- no `memberRef`;
- proof missing, malformed, foreign-site, expired, reused, or for another body or method;
- the nonce store down;
- the shadow user missing or disabled;
- the reader refusing;
- the worker failing or over its limit;
- limiter, audit or secret store down.
Each gives a refusal and no bytes. The route is off (404) unless a server-side deployment setting turns it on. That setting stays off until PLT-030, PLT-031, SEC-024 and slices 7b to 7e are done and ERP-008 gives shadow users their roles (the ADR-0126 item 15 shape).

**Not decided here:**
- the tax invoice and other kinds;
- branding per company;
- asynchronous download;
- evening out refusal timing (bounded only by the rate limits);
- email delivery of PDFs;
- the web screen and its button (Eldon's lane);
- the immutable-ledger wording question from the slice 6 review (Eldon's);
- the brand font in the engine image.

### 6. Build slices (about 400 lines each)
| Slice | Lane, row | Contents | Waits on |
|---|---|---|---|
| 7b | partner, ERP-025 | Engine act-as verifier and the whitelisted method, `ADAPTER_METHODS` entry and drift test, route-guard pass for this method only, nonce store | this ADR accepted; #939 merged |
| 7c | partner, ERP-025 | Early PDF cap, child-process worker with limits, per-tenant concurrency, record-id mapping, measurement on the engine image | 7b |
| 7d | not ours: Eldon, SEC-024 (`services/control-plane/` and the regional store) | `assignment-read` returns the caller's `memberRef` with the role answer (ADR-0087 section 3a) | SEC-024 |
| 7e | partner, PLT-030 and PLT-031 own the session and binding; ERP-025 owns only the handler | Gateway route handler, proof minting, headers (no ETag, CSP, CORP), audit fields, limits, switch off by default | PLT-030 and 7d; live only after PLT-031 (G3) |
| 7f | partner, ERP-025 | Per-site document branding record written on apply, logo checks, neutral fallback | partner confirms decision 4; PLT-017 for the logo bytes |

**Tests**, real engine, in 7b, 7c and 7e:
- another user's document;
- a document of another company;
- a proof for another tenant site;
- a disabled shadow user;
- an expired proof;
- a replayed proof;
- a proof for another body or method;
- Administrator and Guest as subject;
- an over-cap statement refused before HTML;
- a worker over its time limit.
Each one gives the single answer, or its stable code, and no bytes.

## Alternatives rejected
The options under decisions 1 and 4 above. Also rejected: a GET with the record id in the path, which puts the id into logs and history, and serving the HTML page instead of a PDF, which would be a second customer output with its own review.

## Consequences
- The reader gets the caller it was written for, without a service account and without a new identity.
- The engine gains one internal method that is reachable only with the internal token and a valid proof.
- The route cannot go live before the gateway session (PLT-030) and the first live route gate (PLT-031, G3).
- Needed outside this ADR's paths:
  - SEC-024 (Eldon) to return `memberRef` from `assignment-read` (7d);
  - the screen and its messages (Eldon's lane, `web/`).

## Supersedes
none
