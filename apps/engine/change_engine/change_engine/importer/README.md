# Opening balances and master data importer

Status: implemented for offline verification; Tier 3 review pending.
Owner: partner. Plan: ERP-013.

`OpeningImporter(backend)` exposes `validate(batch)`, `preview(batch)`, `confirm(batch, confirmed_by=..., owner_confirmed_distinct=..., plan_hash=...)` and
`apply(batch, confirmed_by=..., plan_hash=...)`. It has no public endpoint or
implicit backend. The supplied `SQLiteImportBackend` is a transactional reference
store for synthetic runs, including file-backed restart tests. Its records are
**import records, not native ledger postings**. This PR does not establish live
posting, financial conformance, or permission behavior on a deployed engine.

## Input and stages

A batch contains `tenant_id`, `company`, `batch_id`, ISO `posting_date`, one
supported ISO-4217 `currency` (`SAR`, `AED`, `EGP`, `QAR`, `USD`, `EUR`, `GBP`), `datasets`, and a mandatory `prevalidation` report.
The server derives the precision from `currency`. If provided, `currency_precision`
must be an integer equal to the derived precision or the batch returns `IMP-SCHEMA`.
`datasets` maps an entity below to row dicts or a DSC-019
`{"rows": [...], "sheet": ...}` wrapper. No unknown batch,
entity, row or mapping field is accepted.

1. **Validate:** authenticate the backend human session and tenant/company scope
   before processing data; no writes. Check schema, sizes, exact numbers, dates,
   the explicit currency allowlist and match against the backend's company
   functional currency (`IMP-CURRENCY`), stable keys, Unicode formula/control
   content, the complete upstream report, server-side DSC-019 checks and
   per-account control reconciliation.
   A failure returns `ok: false` with an `IMP-*` bilingual catalog error, without
   copying raw cells. Validation stops at the first error (maximum one error);
   `errors_truncated: true` means additional errors may remain unchecked. Report
   blockers include safe counts; unresolved near-duplicate name groups also
   expose `name_groups` (each `{"id", "list", "field", "rows"}`, never the names,
   since slice 2b) and the pending `plan_hash` for `confirm(...)`. Arabic
   messages carry `ar_review: unreviewed_arabic` pending ADR-0033 native-speaker
   review.
2. **Preview:** no writes. Return `company`, `posting_date`, `currency`, entity
   counts, exact totals as decimal strings, reconciliation results (`true` for a
   checked control, `null` only when that control and its details are absent),
   `owner_confirmed_distinct`, `master_updates` and per-row `master_update_fields`
   (`changed_fields` and `cleared_fields`). SHA-256 covers version, tenant,
   company, batch identity, date, currency, server-derived precision, canonical
   rows, report, referenced master state, before/after master snapshots and any
   server-recorded `owner_confirmed_distinct`. Object keys are sorted; row order
   is retained and approval changes if rows are reordered. No source spelling or
   financial number is corrected.
3. **Confirm & Apply:** when master name fields trigger near-duplicate name
   groups, an authorised human calls `confirm(batch, confirmed_by=...,
   owner_confirmed_distinct=..., plan_hash=...)` with `opening_import_confirm` capability to
   append distinct group IDs and confirmer server-side (bound to `(tenant, company, batch_id,
   source_digest, pending_plan_hash)` and matched at `preview`/`apply`), never in the source payload. `apply` authenticates early
   using the server-owned backend session's `opening_import` capability,
   tenant/company membership and human identity. Require `confirmed_by` equal to
   that identity and the exact preview hash. Request-supplied roles/capabilities
   are forbidden. Within one transaction, recompute validation and master
   snapshots, claim the company opening, merge and write masters (omitted fields
   are preserved; explicit `""` or `None` clears optional fields) before details,
   and journal the hash, source digest, approver, distinct confirmer and before/after snapshots. A
   changed master requires a new preview approval. An identical committed batch
   returns `already_applied` using its original hash and source digest, found
   before the master and price checks run, so a batch posted before a stricter
   check still answers `already_applied` (N2). That lookup reads the journal again
   under the store's lock, so a posting whose save is still running, or then fails,
   is never answered as already applied (Eldon 9); a batch id with no journal skips
   the lock. An
   altered batch returns `IMP-CONFLICT`. A different batch with any opening rows
   for the same `(tenant, company)` returns `IMP-OPENING-CONFLICT`, including
   legacy reference records without a claim; while an unposted claim in parts
   holds the company it returns `IMP-PARTS-WAITING` (see the parts section). There is no supersede/reversal
   path; master-only batches remain possible. Write/journal failure and
   confirmation (`IMP-CONFIRM`) failures roll back inserts **and
   prior-record updates** and record a sanitized failed attempt with the
   authenticated user ID. The offline failure log is append-only per tenant and
   has no retention cap. Older records without an actor keep a null user ID.
   Rollback or failure-log errors require recovery (`IMP-RECOVERY`). Initial
   entry auth and validation refusals do not write a failure record; `IMP-AUTH`
   raised during `apply` or `confirm` after initial authorization is written to
   the append-only failure log with the authenticated user ID (no secrets or
   caller-supplied roles).

## Entities and invariants

| Entity | Allowed fields | Stable business key |
|---|---|---|
| Customer | customer_code, customer_name, customer_type, customer_group, territory, tax_id | customer_code, else customer_name |
| Supplier | supplier_code, supplier_name, supplier_type, supplier_group, tax_id | supplier_code, else supplier_name |
| Item | item_code, item_name, item_group, stock_uom | item_code |
| Warehouse | warehouse_name, parent_warehouse | warehouse_name |
| Account | account_number, account_name, parent_account, account_type | account_number, else account_name |
| TrialBalance | account, account_type, debit, credit | batch and row index |
| AR | customer, amount, due_date (optional: account) | batch and row index |
| AP | supplier, amount, due_date (optional: account) | batch and row index |
| Stock | item_code, warehouse, qty, amount (optional: account) | batch and row index |

Master keys include tenant and company in storage. Keep the same key field on
subsequent uploads: switching a name-only record to a new code is a different
business key and requires prior owner resolution, never an automatic merge.
Duplicate master keys and opening details that resolve to the same duplicate key return `IMP-DUPLICATE`
("Two records use the same code or name, or differ only in capitals, spaces or
digits. Change one of them."; the Arabic text awaits native review). Twins in one
batch are found before any balance line is matched to a record, so a twin is never
reported as `IMP-REFERENCE`. Every stage's refusal names the list and the row
numbers, never a value: `{"list": "Customer", "rows": [1, 3]}`. Rows count the rows
of that list in the batch: row 1 is the first data row under the header, and blank
sheet rows are not counted, so it is not always the spreadsheet's row number. A twin
of a record that is already stored names only its own row and adds `"existing": true`.
A false twin such as `AB-1` and `ab-1` is solved by giving one of them another
code, also in every balance line that uses it. A record without a code whose name
holds a sign such as `™` or `²` (which changes under `NFKC`) needs a code before a
balance line can point to it: a link must not change under `NFKC` (`IMP-SCHEMA`).
When a name is carried by a record with a code and by one without, a balance line written
by that name goes to the record without a code (the name is its key). The preview then
carries a note (`notes`, `"note": "by_name"`) with list, row and field, never the name, in
both languages; in a claim in parts the row is given per part. Only records of the same
batch or claim are compared, not records stored earlier. The note is not part of the plan
hash.
An opening batch may contain one trial-balance row per account, one AR row per
customer and receivable control account, one AP row per supplier and payable
control account, and one stock row per item and warehouse pair (live per-row
receivable/payable posting is UNVERIFIED, tracked in Q-554).
Opening rows may state `posting_date` and `currency`; both must equal the batch context.

Every detail reference must resolve by a stable master key in the batch or the
existing backend records for the exact tenant/company: trial balance to Account,
AR to Customer, AP to Supplier, stock to Item and Warehouse. Unknown or ambiguous
references return `IMP-REFERENCE`. Every trial-balance row requires `account_type`:
`Receivable`, `Payable`, `Stock` or `Other`, matching its resolved Account master.
An existing Account cannot be reclassified by this importer. Mapping and new
master classifications still need accountant review; the offline store does not
look up a live chart of accounts. Debit and credit are nonnegative and cannot both be positive
on one line. Total debit must equal total credit **exactly**, without tolerance.
Every nonzero control line requires matching nonzero details **for that exact
control account**, even when control lines net to zero. AR, AP and Stock rows
name their control `account` when more than one control account of that type is
present in the trial balance; when exactly one exists, it is defaulted and
persisted on the detail row. Details require their corresponding control account
in the trial balance, even if their amount is zero. Compare AR to receivable
debit minus credit, AP to payable credit minus debit, and stock to stock debit
minus credit per account; mismatches or missing reconciliation return
`IMP-RECONCILE`.

Amounts accept plain ASCII decimal strings, integers or finite `Decimal`.
Binary floats, booleans, exponent strings, separators, negative amounts, NaN and
Infinity are refused. Debit, credit, AR/AP amounts and stock line values
with more decimal places than the server-derived precision return `IMP-PRECISION`,
including excess trailing zeroes. Stock quantity must exceed zero and has at most
2 decimal places by value (Q-557, Q-514 (b), #952 M1): the stock ledger keeps 2 when
`float_precision` is not set, as on our sites, so `12.345` is refused with `IMP-NUMBER`,
row and field `qty` (`12.340` is 12.34 and passes). Under Q-551 (a) the stated stock line
value `amount` is authoritative; a stock line with a quantity and the value 0.00 is refused
(`IMP-STOCK-ZERO`, field `amount`, #967 Eldon M5: the books refuse it at posting), until
Eldon answers whether an opening may hold stock worth nothing. A unit rate is not an input (`IMP-SCHEMA`). The
comparison and preview sum stated line values exactly; nothing is rounded from
`qty * rate`. `derived_rate(qty, amount, rate_precision, currency_precision=...)`
derives the unit rate half up (ADR-0033) at the engine's rate precision. The engine
books quantity times rate, so a rate whose booked value, rounded half up at
currency precision, does not give the stated value back is refused
(`IMP-PRECISION`; for example 200.00 for 3 pieces gives 66.67, which books 200.01),
so totals reconcile exactly. It also refuses a quantity of zero or below, a negative
value and any input that is not a finite `Decimal` (`IMP-NUMBER`). Preview and
apply call it for every stock row at 9 price decimals (Eldon D20), as a check only:
the price is neither stored nor hashed, so plan hashes do not change. A row whose
price does not give its value back is refused and named
(`IMP-PRECISION` with `"where": {"list": "Stock", "rows": [n]}`, plus `"parts"` for
a claim in parts), with its own sentence: check the quantity, or use a bigger unit (Eldon 33). The bench proof of how many price decimals the engine keeps, and
its own stock rounding, stay UNVERIFIED and belong to the posting slice. The market accountant has
not yet confirmed this rule (Q-551), so live use stays refused. Arithmetic
uses up to 38 significant input digits and an independent 128-digit Decimal
context. Q-478 tracks how to import negative opening balances. No tax,
exchange conversion or ledger-entry generation is implemented here.

Caps: 10,000 rows (server may lower), 1,024 characters per text cell, two million
input string bytes including report, 200,000 nodes and 12 nesting levels. Because
DSC-019 accumulates findings and compares names pairwise, each entity dataset is
also capped at 250 rows and a conservative two-million-cell pairwise name
comparison budget before its invocation (`IMP-LIMIT`); this conservative
offline budget must be reassessed before live bulk import. Text starting with `=`, `+`, `-`, `@`, tab or carriage return is rejected (`IMP-FORMULA`) after
NFKC detection-only normalization and leading Unicode whitespace/format/control
removal. Embedded tabs, newlines and carriage returns fail with `IMP-SCHEMA`.
The Arabic directional and joining marks (`\u200c`, `\u200d`, `\u200e`,
`\u200f`, `\u061c`) are default-ignorable, so under Q-556 they are refused in
every field, names included (`IMP-SCHEMA`), before anything is stored. A name
pasted with such a hidden mark is refused; the person retypes the name without
the hidden mark and uploads again. Any other `Cf`
or `Cc` character anywhere in text — including `Cf` default-ignorables such as
`U+200B` (ZWSP), `U+00AD` (SHY), `U+2060` (WJ), `U+FEFF` (BOM), `U+180E` and
Unicode tag characters — is rejected with `IMP-FORMULA`. All text also refuses blank-rendering symbols that are neither whitespace nor
default-ignorable (`U+2800`, `U+1D159`, `U+FFFC`, `U+13441`, `U+13442`; a
non-exhaustive list, UNVERIFIED completeness) and unassigned, private-use and
surrogate code points (`IMP-SCHEMA`). The new Saudi riyal sign `U+20C1` (Unicode 17)
passes by name, because Python 3.12 still reports it as unassigned.
Name fields also refuse
leading or trailing whitespace, any non-ASCII whitespace (including `U+3000`), non-`Cf` Unicode default-ignorable code points
(such as `U+034F`, `U+115F`, `U+1160`, `U+3164` and variation selectors), and
runs of internal ASCII spaces (`IMP-SCHEMA`; refuse, never repair). Names are
**never modified** and non-`NFC` input (such as vocalised Arabic typed with
shadda before fatha, combining hamza/madda, or NFD accents) is accepted verbatim;
under Q-556 name-based master business keys apply Unicode `NFKC` (names are never case folded), so canonically and
compatibility-equivalent twins (fullwidth forms, Arabic presentation forms) are
refused as `IMP-DUPLICATE` both within a batch and against stored masters while
the stored value stays byte-identical to the input. Code keys (`customer_code`,
`supplier_code`, `item_code`, `account_number`, and `warehouse_name`, which is
treated as a code) compare after case folding, collapsing runs of spaces and
folding every Unicode decimal digit (category `Nd`: Arabic-Indic `U+0660` to
`U+0669`, Extended Arabic-Indic `U+06F0` to `U+06F9` and the digits of other
scripts) to ASCII, so `C1`/`c1`, `X Y`/`X  Y` and `C12`/`C١٢`/`C۱۲` are twins.
Superscript and circled digits are not decimal digits; they change under `NFKC`
and stay refused (`IMP-SCHEMA`).
A batch whose key spelling differs from the stored master with the same key
is refused (`IMP-DUPLICATE`), never merged. Folding only finds twins: a link
must spell the master's key exactly (names in `NFC`),
or it is refused (`IMP-REFERENCE`, or `IMP-SCHEMA` for a non-`NFKC` link).
The store carries a key-rule marker (`import_meta`, name `key_rules`). An empty
store gets it when opened; a store that holds records without it, or with another
version, is refused with `IMP-RECOVERY` when opened, before any write, and must be
rebuilt (only synthetic offline stores exist). The importer accepts only exact built-in JSON
types (`dict`, `list`, `str`, numbers, `None`); any subclass is refused with
`IMP-SCHEMA` before it is copied, so a value cannot answer differently on a
later read. Codes, account
numbers, `warehouse_name`, link fields (including `customer_group`, `territory`,
`supplier_group`, `item_group`, `stock_uom`, `parent_warehouse`,
`parent_account` and opening detail links) and batch metadata (`tenant_id`,
`company`, `batch_id`, `posting_date`, `currency`) refuse the five marks above as
well as leading or trailing whitespace, any non-ASCII whitespace, `U+2800`,
non-`Cf` default-ignorable code points, and any value that changes under `NFKC`
normalization (`IMP-SCHEMA`); it is UNVERIFIED whether the live engine strips
whitespace on insert, and live engine collation is still verified on the bench before
production wiring (Q-556, ERP-041). Accepted source spelling is unchanged. Numeric fields
follow their stricter decimal grammar.

## DSC-011 and DSC-019 integration

Use `from_tabular(sheet, mapping)` on a `TabularConnector.extract()` sheet.
Headers map explicitly, one-to-one, to the fields above; unmapped headers and
cells, duplicate headers, hidden content, comments, external links, preambles and
formula cells (including cached numeric values) fail closed. The adapter retains
all source cell text. The flattened model-facing `normalise()` output lacks
formula provenance and is deliberately not used as financial source data.

Run DSC-019 `prevalidate` on all mapped rows before normalization, configuring
its required fields and logical field mapping for the source. Supply its entire
v1 `to_dict()` result or JSON. Accepted-row multisets must match all batch rows
exactly. Quarantine, non-name-group findings, or unconfirmed name groups block
the entire batch; none are dropped or adopted. Current v1 has no confirmed-group
field and no informational finding codes. A caller cannot downgrade a finding
or supply confirmation inside the source payload: near-duplicate master name
groups must be resolved server-side via `confirm(...)`. A supplied report alone
grants no trust. Every stage directly reruns DSC-019 `prevalidate()` on each
submitted dataset with server-owned mappings for master party/item name fields
(never detail links or codes) and posting dates. Missing row date/currency
inherits batch context. Import-required fields and exact control reconciliation
are checked by the importer; transaction-document defaults (`type`/`date`) are
inapplicable to these master/opening schemas. Any unconfirmed server-generated
finding/quarantine/name group blocks the batch, even if the supplied report is
forged and internally consistent. Tests consume real CSV/XLSX outputs and the
unmodified DSC-019 producer.

## Runtime backend and Tier 3 review

`ImportBackend` isolates storage and session authority, as the existing engine
adapter does. A native writer must enforce its own document/link permissions,
resolve account classifications and existing master identities, preserve exact
numeric inputs, and commit its unique journal **in the same transaction** as all
business writes. Never combine independently committing adapter helpers, DDL,
external effects, or a separate journal database with this atomic promise.
Native stock/subledger posting must avoid duplicating control-account effects;
the SQLite reference store makes no native GL changes. Live integration must
prove that behavior before it is exposed to customer traffic. [Q-303](../../../../../docs/open-questions.md)
(answered) asks for live synthetic evidence on the pinned bench, Tier 3 and security
review; the live wiring is built and switched off (see Live adapter below). The SQLite backend maps trusted
`Accounts Manager` / `System Manager` sessions to `opening_import` and
`opening_import_confirm` only when `CHANGE_ENGINE_ENV` is `dev` or `test`. A
live backend must supply a verified mapping.
[ADR-0039](../../../../../docs/decisions/ADR-0039-role-and-permission-mapping.md)
is Accepted; Q-303 (answered) asks for that before importer roles are mapped.
Mapping its roles to the importer capabilities is not built yet: the live
backend maps no engine role (`live.py`, identity), and the mapping above is
offline only (see the switch list, point 10). Production
audit durability and integrity are tracked in ERP-026 and SEC-008.

Before merge: a different model reviews the patch; Eldon records line-by-line
human review (ADR-0031/0035); security reviews the session, tenant, hash and
transaction boundaries; a native speaker reviews Arabic. Synthetic arithmetic
regressions are not official vectors or certification evidence. Production
posting and any applicable accountant/phase-exit acceptance remain separate
review evidence. ERP-013 closes with the live import switched off: the conditions of the switch list below that
wait on a person or another row belong to plan row ERP-052. ERP-013 stays `doing` until Eldon's own line-by-line
review is recorded (Q-303).

## Engine entry point

`entry.load_batch(body)` takes the raw request body (`bytes` or `str`) only and
returns plain `json.loads` output (Q-303). It refuses an already parsed object
such as a framework dict, duplicate JSON keys, `NaN`/`Infinity`, a number that
overflows to infinity or is longer than 60 characters (`IMP-NUMBER`), a lone
surrogate escape (`IMP-SCHEMA`), invalid UTF-8, a body over 8,000,000 UTF-8 bytes
and nesting deep enough to exhaust recursion.
`entry.call(importer, stage, body, ...)` first asks the backend's own identity for a
signed-in human with the import capability, a tenant and exactly one company
(`IMP-AUTH` otherwise, before the body is read, ADR-0046), then runs one stage on it.
Switch-on point 10: the tenant, the company and the person come from that session
only. A body that names `tenant_id`, `company`, `confirmed_by` or `user_id`, and a
`confirmed_by` argument, are refused with `IMP-SESSION` and the field, even when the
value is the session's own; the entry then fills in the session's tenant and company,
and the signed-in user as the person who confirms. Each stage takes only its own
arguments (`confirm`: `owner_confirmed_distinct`, `plan_hash`; `apply` and
`apply_parts`: `plan_hash`; `confirm_part`: `owner_confirmed_distinct`, `part_hash`;
the others none); any other argument is `IMP-SCHEMA` without a field, because a name the
caller sent is never named back. A session with
several companies gives nothing to fill in and is refused: choosing the company is the
session's job when the entry is wired. The importer's own tenant, company and right
checks still run behind it (second layer). On the bench, switch-on test 06e previews and
applies a raw body through `entry.call` and finds the batch booked for the session's
tenant, company and user. No engine endpoint calls it yet; production wiring stays
refused until the bench evidence is recorded and the importer's roles are mapped
(ADR-0039 is Accepted; the importer's mapping is not built).

## One opening in several parts (Q-550 (a))

A company opening larger than one batch may hold (250 rows per list, about 2,000
name characters per list for the near-duplicate check) goes in as parts of one
claim. Each part is a batch with the same `batch_id` (the claim), company, date
and currency, plus `"part": {"number": n, "of": N}` (2 to 40 parts; the whole
claim holds at most `max_rows`, 10,000 rows).

1. `stage(part)` checks the part on its own: schema, text, exact numbers, its
   DSC-019 report and the server rerun, within the per-entity limits as for one
   batch. It stores the part and its fingerprint (`staged`, with `staged` and
   `missing` part numbers). The same part again with the same content returns
   `already_staged`. Other content, another company, date, currency or part count
   is refused (`IMP-CONFLICT`), and a part of another claim for a company that
   already has one is refused: `IMP-PARTS-WAITING` while that set has not posted
   (send the missing parts and post it, or withdraw it first), `IMP-OPENING-CONFLICT`
   once it posted (Eldon 12). A part that would take the stored parts of the claim
   past `max_rows` rows is refused before it is stored (`IMP-LIMIT`), counted under
   the same write lock as the store, so two parts sent at once cannot both pass; a
   repeat of a stored part still returns `already_staged` (Eldon 26). Who sent each
   part is stored with it; a repeat by someone else does not change it (Eldon 11).
   Twin keys (the same code, or the same name when there is no code) inside the part, and
   twins of masters already stored, are refused here (`IMP-DUPLICATE`, with `parts`). A part whose rerun finds near-duplicate names is
   refused (`IMP-REPORT`, `"where": {"parts": [n]}`) until the owner confirms it (1a).
   The `IMP-PARTS-WAITING` refusal gives the waiting set's batch id
   (`"where": {"batch_id": ...}`) to the caller, who is of that company. A batch id that is already in use, by a posted batch or by a
   claim of any company of the tenant, is refused with the same `IMP-CONFLICT`,
   which says nothing about who holds it. Staging after the claim posted is refused
   (`IMP-CONFLICT`) even for an identical part, not `already_staged`; harmless.
   A bad batch number in a call for parts names `"field": "batch_id"` (with `invisible`
   where it applies), and a bad part header names `"field": "part"` (Eldon 16 of #941).
1a. Near-duplicate names inside a part (ERP-013 slice 2b). `preview_part(part)` writes
   nothing and returns the part's fingerprint (`part_hash`) and its groups as
   `{"id", "list", "field", "rows"}`, never the names. `confirm_part(part, confirmed_by=...,
   owner_confirmed_distinct=[ids], part_hash=...)` needs the confirm right and the
   caller's own id. It must name exactly the groups shown, for exactly that part
   (`IMP-CONFIRM` otherwise). It then stores the part and the confirmation in one
   transaction, with who and when (the time comes from the store). The fingerprint
   covers tenant, company, claim, date, currency, part number and every row, so a
   changed part, another company or one more name in a group voids the confirmation.
   Twin keys (the same code, or the same name when there is no code; Q-556) are refused
   before any group is shown, so they can never be confirmed. One name carried letter for
   letter by two or more rows of one list under different codes, or under a code and
   without one (Customer, Supplier, Item), is shown as its own group (rule `same_name`;
   its rows are every row with that name) and refused until the owner confirms it, in a part
   and in one file alike (Eldon 38 of #941). Spellings that differ yet compare equal after
   DSC-019's name normalising already form a DSC-019 group, so only letter-for-letter
   equal names needed this rule; a name already in a DSC-019 group gets no second group.
   Only the list's own rows are read, never a stored record of any company. Q-556 is
   answered by both founders (Eldon 2026-12-24 09:08Z, the partner 13:38Z): once the owner
   confirmed them, two customers may share one name, and the live import lets the second in;
   two suppliers with one name stay refused live. Equal names across parts, and against
   stored customers, are not compared in the preview yet (next slice, Eldon 7 and 41); the
   live import refuses them (`IMP-DUPLICATE`), because the owner never saw them side by side. A supplied DSC-019 report is still held to
   DSC-019's own groups only. A part stored before this rule that holds such a pair has no
   confirmation: the overall check refuses the set (`IMP-REPORT` with `parts`), and a stored
   part cannot take a new confirmation yet (`confirm_part` answers `already_staged`, Eldon 23),
   so such a set is withdrawn and sent again. Withdraw drops the parts and their confirmations, so a resent set is
   confirmed again. The overall check finds the groups again and refuses a part whose
   stored confirmation differs (`IMP-REPORT` with `parts`). The confirmations, with
   their part, groups and confirmer, go into the plan hash; a claim without any keeps
   the hash it had. A one-part confirmation now records when, too.
2. `preview_parts(claim)` and `apply_parts(claim, confirmed_by=..., plan_hash=...)`
   take `{"tenant_id", "company", "batch_id"}`. With a part missing they refuse
   (`IMP-PARTS`, with `"where": {"missing": [n, ...]}`, Eldon 27) and nothing posts. If
   the company's set waits under another batch id they give `IMP-PARTS-WAITING` with
   that id; a posted set, or another tenant's, gives a plain `IMP-PARTS`. A busy or
   broken store gives `IMP-WRITE` in the preview, not `IMP-SCHEMA`. Otherwise every stored part is checked again
   and its fingerprint recomputed from its content (a stored part that changed is
   refused, `IMP-RECOVERY`). Then one overall check runs over all rows together:
   exact balance, each control account against its details, stock against its
   account, twins and references across parts (Q-556 rules). A twin names the
   list, the rows and the parts (`{"list": "Customer", "rows": [2, 2], "parts": [1, 2]}`).
   The preview says `"name_check": "per_part"`: near-duplicate names were compared
   inside each part only, and lists the confirmed group ids (`owner_confirmed_distinct`). Two lines of an opening list (TrialBalance, AR, AP, Stock)
   for one account, customer, supplier or item are refused with their own text: add
   them together into one line (Eldon D19).
3. `apply_parts` posts everything in one transaction with the opening claim and
   the journal, or nothing. A repeat returns `already_applied`; two callers at
   once, one posts. The approval hash covers every row and every part
   fingerprint. Detail keys count rows over all parts, so they never repeat.
   A claim with no opening rows is refused (`IMP-SCHEMA`); masters alone go in one batch.
4. `withdraw_parts(claim)` drops an unposted claim and its parts, so a corrected set
   can be sent (a part cannot be changed in place). It records who withdrew which
   part fingerprints. With the company's set under another batch id it gives
   `IMP-PARTS-WAITING` with that id. Only this claim's own posting refuses it (`IMP-CONFLICT`); a
   one-part batch under the claim's id, of any company, is refused instead (see 1),
   so it can no longer lock the company's opening. A repeat `apply_parts` that returns
   `already_applied` compares the plan hash, which covers every part, and the company; harmless.

Near-duplicate names are only compared within a part, never across parts
(the budget forbids it). Per-customer balances can then be split over two spellings
of one customer in two parts; the total stays right. Twin keys (the same code, or the
same name when there is no code; Q-556 rules) are still refused across parts. A claim in parts and a one-part opening hold the
company in turn. One-part fingerprints, plan hashes and stored records are
unchanged; the one-part path now refuses more (a batch id held by a claim, a stock
price that does not give its value back) and may name a row (`where`). The store gains three tables (`import_claims`, `import_claim_parts`,
`import_claim_withdrawals`); slice 2b adds `staged_by`, `confirmed_groups_json`,
`confirmed_by` and `confirmed_at` to `import_claim_parts` and `confirmed_at` to
`import_distinct_confirmations` (old stores are migrated; a store that cannot be
migrated gives `IMP-RECOVERY` and its connection is closed, D8).

## Where a refusal sits (Eldon D4, D13)

A refusal about a row gives `"where": {"list", "rows", "field"}`: the list, the 1-based
row and the field of the schema, in parts also `"parts"`. A key the caller made up is
never named (list and row only), and no cell value is ever returned. A refusal about
the batch header names the field (`{"field": "posting_date"}`). References name the
link field; a control account whose details do not add up names its trial balance
line. A cell refused for a sign that does not show (a control sign, a default-ignorable
sign such as a hidden direction, joining or zero-width mark, or a blank-looking symbol)
adds `"invisible": true` and says so in its own sentence; the code stays `IMP-SCHEMA` or
`IMP-FORMULA`. Any other format sign, such as the visible Arabic number sign, keeps plain
`IMP-FORMULA` without `invisible` (Eldon 29 of #941). The stock price sentence now comes only with `"field": "qty"`; an
amount with too many decimals names `amount` and keeps the currency text. Still
without a row: the balance of the whole trial balance (`{"list": "TrialBalance"}`),
size limits (`IMP-LIMIT` names the list when one list is too long), the report
checks (`IMP-REPORT`), authority and store refusals. A twin (`IMP-DUPLICATE`) names
its list and rows but not yet the field. A cell holding only a hidden mark is named
as an invisible sign too.

## Live adapter on the engine site (slice B, switched off)

`live.FrappeImportBackend` is the second `ImportBackend`. It runs inside the engine site
and posts one approved opening (one part or a set of parts) in one database transaction,
through the engine's own documents only. `LIVE_POSTING_ALLOWED` is `False` in
`live_store.py`, and a test pins that; the check sits in the state store's own constructor,
so neither the backend nor a state store built directly writes a row while it is off. Until slice C (bench evidence) is recorded and ADR-0039 is Accepted, the
class can only be built for a bench run (`bench_evidence=True` on a `dev` or `test`
engine). Capabilities come only from the trusted session; engine roles are never mapped.

- **State.** `live_store.py` keeps the offline store's rows, refusal codes and
  idempotency in `ce_import_*` tables on the site database, with times from
  `UTC_TIMESTAMP(6)`. Keys and ids use a binary collation, so the engine's
  case-insensitive collation cannot merge two keys the importer keeps apart. The tables
  are made by `live_schema.ensure_tables` in the install and migrate hooks (`hooks.py`),
  never during an import, because DDL ends a transaction (`database.py:451-457`). The
  package loads its names lazily, so the hook imports on an engine without `services/`.
- **One transaction.** `transaction()` refuses to start if writes are pending, if the
  engine would commit after many writes (`auto_commit_on_many_writes`,
  `database.py:443-445`), if the import, test or patch flags are set, or if nested. It
  takes `SELECT … FOR UPDATE` on the one lock row first, so two callers queue: one site
  is one tenant. It registers a before-commit callback, so any commit while posting
  raises instead. A background job left for after the commit is refused. The one commit
  comes at the end; any error rolls back everything, and a failed rollback gives
  `IMP-RECOVERY`. Engine pop-up text is cleared (ADR-0016). Journal and claim reads
  inside it lock.
- **A rollback by someone else (M1).** A full engine rollback empties the commit queue
  and drops our lock and rows (`database.py:1201-1216`). A before-rollback watcher then
  puts the commit guard back and marks the transaction spoilt, so no later commit, ours
  included, can persist the rest. It re-arms through the after-rollback queue, never the
  queue it runs from (the engine's queue loop has no bound, `utils/__init__.py:1272-1276`),
  and the guard re-arms it after a refused commit, because `commit()` empties both rollback
  queues first (`database.py:1188-1193`). In the pinned frappe, no full rollback sits in the
  insert, save or submit path: the 28 engine rollbacks among 31 hits (grep of `rollback(`
  without tests, patches and commands) are in request and job handlers, data import, rename, workflow, email and desk
  tools. The two in erpnext (`stock_controller.py:2145,2160`) are ledger-preview endpoints.
  hrms and other apps were not read. A deadlock rolls back on the server with no engine call
  (`database.py:246-251`, `QueryDeadlockError`), so no callback sees it: before the
  commit our opening row is read again, and a missing one gives `IMP-RECOVERY`. A batch of
  masters only has no opening row: there we rely on the deadlock error reaching us.
- **An error from the commit (M2).** The engine raises from `commit()` either before the
  COMMIT (a before-commit callback, the SQL) or after it (after-commit callbacks,
  `database.py:1193-1199`). Our batch row is then read in a new transaction: found with its
  plan, the opening is booked and the answer is `applied`; not found, it was rolled back
  (`IMP-WRITE`); not readable, or a transaction without a batch row, the outcome is not known
  (`IMP-RECOVERY`), never "rolled back".
- **Masters.** Masters are engine documents saved with the calling user's own rights.
  Links (groups, territory, unit, parent account or warehouse) are checked first and
  refused with list, row and field. Any other engine refusal becomes `IMP-AUTH`,
  `IMP-DUPLICATE` or `IMP-WRITE` with list and row, never engine text. The engine's
  refusals carry no row or field we can trust (only its own message text, which is never
  parsed or shown), so every such refusal says what it cannot name: `not_named` is
  `["field"]` when the row is known (a master, an invoice) and `["rows", "field"]` for a
  whole document (the journal entry, the stock reconciliation), and the message says so in
  both languages. An update writes only the fields this file changes against the last
  import (#967 M1): an empty cell clears the field in the engine too (or puts back its
  default, such as the group from the selling settings), and a field the file repeats or
  never gave (a tax id, group, territory or parent set by hand) is left as the engine has
  it; a file that repeats the old value never overwrites a value set by hand since. If the
  file changes a field that the books hold with neither the last import's value nor the
  file's (changed by hand since), the row is refused with `IMP-HAND-CHANGED`, list, row and
  field, and nothing is written. The way out: put the same value in the books and in the
  file (or send the last imported value again), then send the file again; resending the
  file unchanged is refused again, because the refusal keeps the last import as it was.
  It is refused at apply, not shown in the preview: the
  preview and its plan hash know only our own record, and only the read of the engine
  document inside the posting's transaction is current. An earlier value that no longer
  resolves (a group deleted since) counts as changed by hand; so does a default that the
  settings changed since. The account type, the item's stock flag and the company of an
  account or warehouse are written only when the record is made (M2). The caller's write
  right on the document is checked before anything of it is read. The audit's prior value
  of an update is the engine document as read in the same transaction, just before our
  save: every field the update may write (account type in our words, parents as the engine
  names them); our own codes come from our record. The audit's value after takes what the
  engine holds for every field the file did not write. The hashed plan is not changed. `master()` reads
  the importer's own folded key (Q-556). Items and parties are site-wide in the engine: a
  record holding the same item code, customer name or supplier name that this importer did
  not make is refused (`IMP-DUPLICATE`, field named). Two customers with one name (#952 M4,
  Q-556) are let in when this row and every customer holding the name are our own records
  of one group of equal names the owner confirmed in this batch (one file, or one part of a
  claim); a name equal only in capitals stays refused. The engine then names the second
  "<name> - 1" (`customer.py:129-140`), so our customer code is written on the customer card
  (`customer_details`, on insert only; #967 Eldon 15). It shows on the card, not yet where a person
  picks a customer: the engine's existing setting for that, the Customer's search fields (Customize
  Form, a property setter; `customer_details` is a text field, which `doctype.py:1451-1466`
  accepts), would show it under the name in every customer picker. Setting it is site setup
  outside this importer (a fixture or the Blueprint's configuration), not done here, and not
  checked on the engine. A supplier with a name another
  supplier holds is always refused (the engine names suppliers by their name,
  `supplier.py:108-111`). The same check runs when a file renames a customer or supplier
  (#967 Eldon M4). After every save, free text the engine stored otherwise than sent (it
  takes HTML out, `document.py:2849-2889`, and trims a customer name when customers are named by name, `customer.py:124-125`)
  is refused with `IMP-STORED-DIFFERENT` and the field (#952 Low 4); choice and link fields
  keep the engine's own spelling and are not compared. Each record also keeps what the
  books held right after our last write of each field (`engine_json`, store layout 2, #967
  Eldon M2); "changed by hand" compares with that, so a value the engine filled in (an item
  without a name gets its code, `item.py:206-207`) or spelled its own way (a link,
  `document.py:2567`, `:2600`) is never taken as a hand change; only written fields are
  renewed, so a value set by hand stays protected.
- **The same document (#1024 Eldon M1).** A record keeps the engine name of its document, and the
  engine's rename moves only its own links (`rename_doc.py:150-235`). So each record also keeps
  the document's `creation` in `engine_json` (read back after the insert, to the microsecond; a
  rename keeps it, a new document of the same name has another). At every use the import
  compares it: an update of a customer, supplier, item, warehouse or account, and every opening
  line that names one, read the document's `creation` with a lock; the rule for equal names
  compares name and `creation` of every holder (a plain read, as before); a holder with the `creation`
  of a record of ours and our name in other capitals is our document renamed in capitals only, so the
  reason is `IMP-RECORD-CHANGED`, not `IMP-DUPLICATE`, whatever the order of the file (#1045 L2); the
  row named is then the row of the file that meets the name (for example a new customer of the same
  name), not our renamed record. A rename in accents only on this path still gives `IMP-DUPLICATE`:
  refused all the same, with the less exact reason. A
  renamed, deleted or replaced document refuses the whole import with `IMP-RECORD-CHANGED`,
  list, row, field and a plain sentence. The name read back with `creation` must equal ours
  exactly: the books find a name regardless of capitals and accents, and the engine allows a rename
  that changes only those (`rename_doc.py:360-362`, "for fixing case, accents"), so "ALPHA" for our "Alpha" is refused the
  same way, never with a wrong reason further on (#1024 N1). Ways out (#1024 N2): renamed, give
  the old name back exactly; deleted, the owner sends the same record under a new code (a
  warehouse: a new name) in every list that names it, or we restore the deleted record, which
  puts its old `creation` back (`deleted_document.py:60-87`; on the bench the restored customer kept it to the
  microsecond and the next update applied, `test_erp_013_live_bench_switch_on.py` test 05); replaced by a new
  document of the same name, a new code for a customer or supplier would meet that name
  (`IMP-DUPLICATE`, the site-wide name check); for an item a new code is a new name, and accounts
  and warehouses have no such check, so a new code works there, and "ask us" in the sentence is the
  cautious way for every kind (#1045 L4). The update compares it after the caller's rights are checked. A record kept without `creation` (layout 1, or written
  before #1024; only bench sites, as the import was never on) is refused the same way and never
  filled in: which document is ours can no longer be told, and filling it in from today's
  document could approve a stranger's record.
- **Opening.** Each receivable or payable row becomes one opening invoice, in the
  opening tool's own shape, with its own control account (Q-554). The tool itself is
  never called: from 50 rows it queues and commits (`opening_invoice_creation_tool.py:247-294`).
  Stock goes on one opening stock reconciliation at the derived rate (ADR-0045), and its
  row account must be the warehouse's stock account. All other lines go on one opening
  journal entry, with the temporary opening account taking the controls' net. Entries are
  submitted with `_submit()`, frappe's own submit (`document.py:1253-1255`); the journal
  entry and the stock reconciliation override `submit()` to queue above 100 lines
  (`journal_entry.py:191-195`, `stock_reconciliation.py:1326-1338`; the queued job then
  calls `submit()`, `submission_queue.py:95`), so more than 100 lines post in the foreground. Every stock line is
  checked before any opening document is made (the masters of the batch are written first and roll back with it).
  A stock quantity with more decimals than the engine keeps
  is refused with `IMP-NUMBER` at its row, field `qty`: what it keeps is the smaller of the field's
  precision (the field's own, else the site's float precision, else 3: `document.py:2926-2952`,
  `meta.py:830-842`) and the stock ledger's, `cint(float_precision) or 2` (`stock_ledger.py:792`,
  `:1461`; #952 M1). The engine would round it (`stock_reconciliation.py:621-624`, `:979`) and post another value.
  On the bench (switch-on test 03), with the site's setting blank, 2 and 9 (the form offers blank and 2 to 9, and
  the ledger keeps `cint(float_precision) or 2`, so never fewer than 2), 1.25 posted exactly, so the preview's 2 is
  the rule; only a value of 1 written directly (the form does not offer it) reached this refusal. A fraction on a unit
  that must be whole (`Nos`, the site's default unit) passes the preview; the engine refuses it on the stock
  document (`stock_reconciliation.py:95`, `transaction_base.py:452-517`: the item's stock unit with
  `must_be_whole_number`), which gave `IMP-WRITE` without a row (finding F2 of the bench job run). The item's unit and
  that flag are now read in the books first, and such a row is refused with `IMP-WHOLE-UNIT`, its row and field
  `qty`, before any opening document (2.00 is whole). The engine's own whole-number check stays as the second
  layer.
  Opening invoices are inserted with the flag the engine's own opening tool sets,
  `dont_auto_add_taxes` (`opening_invoice_creation_tool.py:289-291`, #952 Low 2), so no tax
  rule is added on top of an opening amount (on the bench, switch-on test 04, asserted: with a tax rule naming the
  company's default template and the accounts setting that adds its taxes, an ordinary sales invoice got 15 % and the
  opening invoices no tax row; with the default template alone the ordinary sales invoice got none; no ordinary
  purchase invoice was tried. Printed, not asserted: the opening invoices keep the template's name with 0 tax rows
  (GitHub run of 2026-12-28); whether that name has any later effect is UNVERIFIED). The stock document is posted at 00:00:00 of the
  batch date, never at the clock of the run (#952 Low 5). Our own sums use 128 digits, as the
  preview does (#952 Low 6).
- **Income and expense accounts (#952 M2).** The engine refuses an income or expense account
  in an opening (`gl_entry.py:207-217`), and the file's account list does not say which
  accounts are income or expense. So before anything is submitted, the `report_type` of every
  trial balance account with a debit or credit is read in the books; any account of this
  company that is not a balance sheet account (or cannot be read) refuses the whole opening
  with `IMP-OPENING-PNL`, list `TrialBalance`, its rows and field `account`, and a plain
  sentence. A line of 0 is not posted and not refused. This stays so until the accountant gives
  the rule for a company that starts in the middle of its year (a question for Eldon).
- **The engine's reason, for the operator (#952 M3).** Every engine refusal caught by the import
  (permission, duplicate, any other) is written as one JSON line (batch, list, rows, the
  error's type and its text, cut at 2,000 characters; when a failure row is not written, also the
  user id the row would have held, in the books the session user, usually an email address, #1045 L3)
  to the site's own file
  `sites/<site>/logs/change_engine_import.log`. Only the operator reads it (server file access;
  the engine's web server does not serve it: on the bench, switch-on test 06 asserts that every path tried, with and
  without tokens, got 404 from the engine's route guard and none returned the line, while an allowed read returned its
  data; with the guard switched off in a copy (a run by hand, not in the repo) none returned the line either, so the
  guard is a second layer. The headless image's entry, `change_engine.wsgi:application`, started on the bench as
  `docker-compose.headless.yml` starts it, answers every one of those paths, signed or not, with its own 404 "Not
  Found" (switch-on test 06b; a login attempt gets 404 there and 401 from the dev server, which shows the entry is
  the one answering). nginx in front of that entry, as a bare `location /` with `proxy_pass` in two forms (the path
  passed as written, and the path decoded and resolved by nginx), turns none of the 19 log paths into an allowed one:
  every answer is the entry's 404, or nginx's own 400 for the one path that climbs above the root,
  `/assets/../../logs/...` (switch-on test 06c; it also shows that the resolving form does resolve a written `..`,
  so it can turn other refused paths into allowed ones). This says nothing about a proxy that serves files itself
  or the base image's own proxy template. Not covered: the built headless image itself (the entry ran
  in the bench's development image) and our own gateway, which is a different proxy); it rotates at 1 MB and keeps 10 files. It is a file, never
  the database, so the rollback cannot take it back, and never `frappe.log_error`. The line is
  JSON with every non-ASCII sign escaped, so a line break in the engine's text cannot forge a
  log line. The text can hold names from the file (the engine's own message); whole rows,
  tokens and tax numbers are never added on purpose. Rows there are counted over the whole
  claim for a claim in parts, while the owner sees part and row. A failure to write the log
  never changes the answer. The owner's answer stays as it was. After `IMP-BUSY` (below) no failure
  row is tried; one line ("busy: failure row not tried") is written instead (#1024 N3). Kept today (#1024, our Low): the
  ten rotated files are never removed, the text can hold names and tax numbers from the engine's
  message, and several processes of one site write the same rotating file. How long the log is
  kept is part of the open decision on keeping customer data (Still open, point 8).
- **Busy books and settings (#967 Eldon Lows 2 and 5).** A company without exactly one
  temporary opening account is told so (`IMP-TEMPORARY-ACCOUNT`); a lock wait, a deadlock or a
  save by somebody else in the same seconds gives `IMP-BUSY` ("try again"), not "check the
  whole row". This holds for a wait on the lock row and on a locking read too (mapped in
  `transaction()` after the rollback, #1024), and when the failure row of another refusal then
  waits for the same lock: that row is not written, the operator log says so, and the first
  answer stands. After `IMP-BUSY` itself no failure row is tried (#1024 N3; the smaller of the two
  fixes: no lock and no wait time changes, and it is shown offline, while a shorter wait on the
  lock row would need the engine to prove it). The second person now sits through one lock wait
  before "try again", two when the batch is already booked (the exact-retry read waits first);
  each is the database's lock wait timeout (MariaDB's default 50 s, not changed in
  `infra/dev/docker/my.cnf`). Measured on the bench (two-connections test 04, the limit set on the waiting session
  only): 2.01 s and 4.02 s at a 2 s limit, 4.01 s and 8.02 s at 4 s on the local bench (2.0, 4.01, 4.0 and 8.01 s in
  the GitHub run of 2026-12-28), no failure row, one operator line each; the
  wait is the limit times the number of waits, so at the default it would be 50 s and 100 s (calculated, not run). A trial
  balance line on the temporary opening account is refused before anything is submitted
  (`IMP-TEMPORARY-LINE`, list, row, field `account`; #1024 Eldon L2): that account must end at
  zero. No lock row, no import (`IMP-RECOVERY`, #952 Low 1). A batch id longer than the
  140 characters the store keeps is refused in the preview (`IMP-LIMIT`, field `batch_id`,
  #952 Low 3), and its failure row is kept without the id.
- **Due dates (switch-on point 6).** Every AR and AP line states its own `due_date`, a
  Gregorian date written year-month-day exactly; a missing, blank or other spelling (another
  order, other digits, a time, an impossible day, a space around it, or a Hijri year such as
  1447-09-15, recognised by the pre-validation's own date check) is refused in the preview
  with `IMP-DUE-DATE`, list, row and field `due_date`, in one file and in parts. No date is ever filled in (partner, 2026-12-31: "A as
  recommended for all opened cards", #950 comment 8253059538). The date counts in the plan
  hash. Each opening invoice gets its line's date; before the commit the invoice and its live
  payment ledger rows are read back and must hold exactly that date (`IMP-DUE-DATE-KEPT`,
  list, rows, field `due_date`; nothing is posted). The engine clears payment terms on an opening invoice
  (`accounts_controller.py:780-788`, `:2898-2901`), so a customer's default terms do not move
  it (switch-on test 06d). A due date before the opening date is refused with
  `IMP-DUE-DATE-EARLY`: the engine refuses an invoice due before its posting date
  (`party.py:758-760`, called from `accounts_controller.py:1163-1185`; test 06d shows it), and
  every opening invoice posts on the opening date, so a balance that fell due before the
  opening cannot be brought in with its true date yet. One customer (or supplier) and account
  holds one line (the twin rule), so one balance cannot be split by due date. Both are
  questions for the accountant before the switch (ERP-052).
- **Check before commit.** Before the commit, the ledger of this batch's vouchers is
  read per account (`CAST … AS CHAR`, never floats). It must equal the approved trial
  balance, with the temporary account at zero, and no repost or submission-queue row may
  point at a voucher. Only this batch's vouchers count, by type, number and company.
  Otherwise everything rolls back (`IMP-RECONCILE` naming the trial balance rows of the
  accounts that differ, or `IMP-RECOVERY`). The open amount per party and account in the
  engine's payment ledger (`delinked=0`, this batch's invoices only) must equal the
  approved receivable and payable rows: the payment ledger books receivables as debit
  minus credit and payables as credit minus debit (`accounts/utils.py:2004-2011`). A
  difference rolls back with `IMP-RECONCILE`, list, party rows and field `amount`. Right
  after the stock reconciliation posts, item-and-warehouse repost rows for its pairs
  (Queued, In Progress or Failed) refuse the whole opening with `IMP-STOCK-LATER` and the
  Stock rows (its sentence says both causes and the way on, #967 Eldon M3: the items moved
  after the opening date, or an older revaluation waits or failed): with later stock movements the engine makes them with no voucher number
  (`stock_controller.py:2057-2068`, `:2569-2601`, `item_based_reposting`), and a background
  job would change those later movements after our commit. An old row of such a status
  refuses too; the message says only that a revaluation is waiting, running or failed
  (#967 L2; the pinned status options are Queued, In Progress, Completed, Skipped and
  Failed, `repost_item_valuation.json:81`). The stock ledger of the stock reconciliation is
  then read back per item and warehouse (#967 M3): one row per approved pair, none other,
  with the quantity after the row equal to the approved quantity and the value and the
  value difference equal to the approved amount. For a row without batch the engine sets
  the quantity after the row to the row's quantity (`stock_reconciliation.py:978-979`),
  asserts quantity and value, value = quantity × rate rounded to the currency
  (`stock_ledger.py:1415-1428`, `:1449-1452`), and writes quantity, value and difference
  before the submit returns (`stock_ledger.py:186`, `:220-244`, `:1517-1531`); the quantity
  moved (`actual_qty`) is 0 there. The difference is what reaches the ledger, so stock held
  there before the opening is refused too, with its own sentence (`IMP-STOCK-HELD`, field
  `warehouse`, #967 Eldon M3). On the bench that sentence was not reached: the engine's own check of an opening
  stock document (`stock_reconciliation.py:1097-1144`, any uncancelled stock entry of the pair up to the opening's
  date and time, even one back at zero) refused first, with `IMP-WRITE` without a row (switch-on test 02; finding F1
  of the bench job run). The same read is now made before any opening document (`stock_held_before`, exact item and
  warehouse pairs, up to the batch date at 00:00:00): such rows are refused with `IMP-STOCK-HELD`, every held row,
  field `warehouse`. It is stricter than the engine in two points, both the safe way: entries of an older opening
  stock document count too (one entered by hand is refused earlier, an older import of the pair would end here at
  the read-back), and a row equal to the pair's current quantity and rate is refused too, where the engine would
  drop it from the document before its own check (`remove_items_with_no_change`, `stock_reconciliation.py:537`;
  before, when only some rows were unchanged, the read-back then missed the pair and refused with
  `IMP-RECONCILE`, and when every row was unchanged the engine refused the empty document with `IMP-WRITE` and no
  row). Exact pairs: the query returns the
  held pairs of the whole batch, and only the exact pair filter maps them back to rows (two tests, #1223 read L1). A
  movement later than 00:00:00 is `IMP-STOCK-LATER`'s case. The read-back above is the second layer for this read
  (by reading the pinned source). The hand-opening check (`IMP-OPENING-MANUAL`) covers opening documents only. Any other difference rolls back with `IMP-RECONCILE`,
  Stock rows and field `qty` or `amount` (`not_named` for a missing, doubled or stray row).
  A refusal that spans AR and AP rows names one list (the first, with its rows); `where`
  carries one list by design and the parts mapping depends on it (#967 L3).
  The prior-value audit and the journal are written in the same transaction.
- **What a rollback does not undo (M4).** Only after-commit jobs are caught. The global
  search entry the engine queues in Redis on every save (`global_search.py:233-277`,
  `:416-419`) is no longer written during the transaction: the engine's own per-site switch
  `disable_global_search` (`:239`) is set on a copy of the request's configuration
  (`frappe/__init__.py:238` builds it per request) and put back afterwards, and the entries
  of what was committed are queued after the commit (best effort). A direct `enqueue` and
  caches still survive a rollback; core erpnext at the pins has no direct enqueue in these
  paths; hrms and other apps were not read. The bench checks the job queue length around
  every opening it posts or refuses and around master-only batches, applied and refused
  (test 11).
- **An opening entered by hand (L3).** Before it writes, the import refuses with
  `IMP-OPENING-MANUAL` (a plain reason) if the company has an opening journal entry
  (`is_opening` or voucher type Opening Entry), opening invoices, an opening stock
  reconciliation, an opening stock entry or an opening payment entry (#967 Eldon M1; both carry
  "Is Opening" in erpnext 15.129.2), drafts included, or opening rows in the ledger, that the importer did not
  post. It only reads; it never changes or deletes them. In the claim, inside the posting's
  own transaction, these reads are locking reads (`FOR UPDATE`, #967): they see what others
  committed and, under the database's default repeatable read, hold what they read until
  our commit, so an opening entered by hand meanwhile waits for ours. Cost: sales and
  purchase invoices and stock reconciliations have no index on `company` at the pins
  (their doctype files; journal entry and ledger rows have one), so the lock holds those
  whole tables, and the company's journal entries and ledger rows, while the opening posts;
  other users' saves of those documents wait, and so, since #967 Eldon M1, do their stock
  entries and payments. The lock orders the two, it does not refuse
  the second: an opening entered by hand that waited still saves after our commit, and the
  books then hold both. Shown on the bench (`test_erp_013_live_bench_two_connections.py`): an opening
  invoice entered by hand while the import held its claim for 3 s waited and then saved (about 3.5 s on the local
  bench, 3.14 s in the GitHub run of 2026-12-28); test 01 also asserts the wait as the database shows it (a row lock
  wait counted and the hand connection inside its statement while the import held its claim, its save returning only
  after the release); one entered first and left open made the import wait (3.01 s local, 3.0 s GitHub) and refuse
  with `IMP-OPENING-MANUAL`. With the locking reads taken out in a copy (runs by hand, not in the repo) both tests
  went red; in the run of fix round 1 on the local bench the hand opening then saved in 0.91 s with no row lock wait
  counted, and the import booked beside the open hand opening. Even so, nobody may enter opening
  documents in the books while an import runs.
- **Store version.** `ensure_tables` records the store's layout and key-rule versions in
  `ce_import_meta`; the store is refused (`IMP-RECOVERY`) at construction, before any read, if
  they are missing or differ. Layout 2 only adds `records.engine_json` (#1024 item 10). An
  empty unstamped store, or one stamped layout 1 with key rules 1 (empty or filled), is brought
  forward once in the migrate hook: behind the lock row the stamp is read, the column is added
  if missing (`ADD COLUMN IF NOT EXISTS`, the column text shared with the table, so a second migrate
  in the same seconds finds it made; DDL commits first, so the lock row cannot span it; the change waits for any
  transaction on the table), then the stamp and the column are read again behind the lock row
  and the stamp is changed last. A failure half-way leaves layout 1, still refused, and the next
  migrate finishes the step. An unstamped store with rows, or any other version, stays refused;
  with nothing to do the step rolls back at once, so the lock row is never left to the caller.

Bench run: `tests/test_erp_013_live_bench*.py` (three classes), inside the engine container with
`services/discovery/prevalidate` on the path. The `erp-013-opening-import-bench` job of
`.github/workflows/real-bench.yml` runs them on a stack and site of their own (`infra/dev/docker/run_erp_013_bench.py`,
with `docker-compose.erp013-test.yml` for the read-only mount); a skip or fewer tests than expected fails it. What
they showed is in the ERP-013 session logs in `docs/log/` (the live adapter of 2026-12-24 and the bench job).

## Still open

- **How long stored parts are kept (#952 Low 7, decided, not built).** `ce_import_claim_parts`
  keeps each part's source (names and tax numbers) with no end date. Decided on 2026-12-24 (the
  partner's "II: A", see the partner's sprint log of 2026-11-26 in `docs/log/`): the stored file
  content is deleted when its claim posts (the digests and who sent and confirmed them stay); an
  unposted claim is withdrawn after 30 days, with a notice first; the operator log keeps 30 days;
  the audit and our records stay as long as the books; a lawyer confirms the period per country.
  Withdrawing already deletes the stored parts. The code is owed in plan row ERP-052, not here.
  The failure log keeps codes only, but the audit (`ce_import_master_changes`) and our records
  keep whole rows, with names and tax numbers, as long as the books (#1024 Eldon L4).

**Before `LIVE_POSTING_ALLOWED` may change** (#1024 Eldon L5; the one list, kept here only). It is
`False`, a test pins it, and no code outside tests builds the live import.

1. Eldon M1 (the same document) is closed: done in #1024 (`creation` kept and compared).
2. The table layout is fixed: done in #1024 (layout 1 brought to layout 2 in the migrate hook).
3. ADR-0045 and ADR-0046 are Accepted (both Proposed today; ADR-0041 and ADR-0073 too). ADR-0039 is Accepted.
4. A GitHub job runs the bench classes and is green: done. The job exists
   (`erp-013-opening-import-bench` in `.github/workflows/real-bench.yml`, runner
   `infra/dev/docker/run_erp_013_bench.py`) and its command passed on a clean local bench; its first GitHub run
   (2026-12-28, head 82938911, run 52391582637) ran 26 tests in 132 s with no skips and passed; with tests 06b,
   06c, 06d and 06e it runs 30. It was green at the heads of #1223 (26 tests) and #1226 (28 tests), and it runs again
   on every pull request that touches the engine, so it checks each later head itself. The run also shows on the pinned engine what was offline only before
   (`test_erp_013_live_bench_switch_on.py`): draft opening stock and payment entries hold the company (a payment
   keeps "Is Opening" only with advances booked apart); the site's own float precision; no tax on opening invoices
   of a company with a default template and a tax rule; #1024's `creation` check with the name read back after a
   rename in capitals or accents only (N1), and the layout step with `ADD COLUMN IF NOT EXISTS` on MariaDB 11.4.13;
   a restored record keeping its `creation` (N2); the engine's web server not serving the operator log (#1045 L5).
   Findings F1 (stock held before the opening) and F2 (a fraction on a whole-number unit) are fixed
   (`IMP-STOCK-HELD` and `IMP-WHOLE-UNIT` with their rows, see Opening and Check before commit) and shown on the
   pinned engine: switch-on tests 02 and 03 passed in the bench job of #1223 and on a local bench.
   The operator log check now also covers the headless entry and a proxy in front of it (switch-on tests 06b and
   06c: every path refused, the line never served; on a local bench, 28 tests passed). Engine refusals the importer still does not read before posting, so the owner
   still gets `IMP-WRITE` without a row (read in the pinned source, not run; they arise only for masters that
   already exist in the books): a disabled stock unit, an item with serial or batch numbers, a group warehouse, a
   disabled or end-of-life item, a customer-provided item, and stock reserved at submit (#1223 read L3).
5. A run with two connections: done on a local bench and in the GitHub run of 2026-12-28
   (`test_erp_013_live_bench_two_connections.py`, in the job of point 4). An opening entered by hand in the same seconds waits for the import's commit and is then saved beside
   it, or, entered first and left open, makes the import wait and refuse (`IMP-OPENING-MANUAL`); with both writing
   sales invoices nothing books half (one order of the two, run once). The hand document was always a draft opening
   sales invoice; the other five kinds of hand opening were not run with two connections. Two imports at once: the second person waits one lock wait before `IMP-BUSY`,
   two when the batch is already booked (#1024 N3), measured as the limit times the waits (see Busy books).
6. Due dates per invoice: done (see Due dates; switch-on test 06d). Owed in ERP-052: a path for a company in the
   UAE, and the accountant's word on overdue opening balances and on one balance with several due dates.
   Also owed in ERP-052, found in our own read and not fixed yet: a customer or supplier line of 0.00 has no
   ledger row on the live engine, so the read-back would refuse the whole file. The preview shows no due dates,
   so the owner confirms dates they cannot see. An old one-file batch that is already booked answers with the
   missing due date, not with "already applied" (offline store only).
7. The accountant confirms Q-550, Q-551 and the start in the middle of a year, and answers an open question: may
   opening invoices be booked without tax rows, as the importer books them today? We found no recorded decision on
   it in `docs/decisions`, `docs/compliance`, `docs/research`, `docs/open-questions.md` or the plan row.
8. How long customer data is kept: decided 2026-12-24 (Still open, above); its code and the lawyer's confirmation
   are owed in ERP-052.
9. The operator's step for very large openings, and jobs or caches that survive a rollback (ERP-052).
10. The entry point takes tenant, company and the person from the trusted session only (Q-303): done (see Engine
    entry point; switch-on test 06e). Owed in ERP-052: a native reader for the Arabic, and the caller's rights are
    settled with the role mapping before the import is switched on (ADR-0039; the reviews for Eldon's side of #1223
    and #1226). Also owed in ERP-052: a route that calls `entry.call` (none does yet), something that builds the
    session and maps roles to the import rights, and every later route pinned to `entry.call`, the only place that
    keeps the session rule. Q-946 (which look-alike codes and names the importer refuses) is answered before the
    importer is wired. The live import stays off until then.
11. The switch as its own Tier 3 PR.

Also left (not conditions of the switch): showing our customer code in the customer picker (#967
item 15; the engine's search-fields setting, site setup outside the importer, see Masters); Eldon's D4 and D13 and his points 11 and 27 are in
(slice 2b); the other six tests of his item 50 (their text is not in this repository), his open
answers on item 7 (similar names in different parts are not compared) and item 56 (what
withdraw may do and who may do it); and the founders' answer on whether an opening may hold stock
worth 0.00 (refused until then, `IMP-STOCK-ZERO`, #1045 L5).
ERP-052 carries these once ERP-013 is done.

Run from the repository root:

```bash
PYTHONPATH=apps/engine/change_engine:. python3 -m pytest apps/engine/change_engine/change_engine/tests/test_erp_013_*.py -q
```
