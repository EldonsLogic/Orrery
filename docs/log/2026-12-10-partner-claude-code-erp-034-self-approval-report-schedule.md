# Session log: erp-034-self-approval-report-schedule

Date: 2026-12-10
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder sub-agent, security task); advisor calls: 2
Plan IDs: ERP-034

## Summary
The self-approved review report now selects one tenant's rows by indexed tenant, flag and time columns before it decodes anything, with the same output as before; a weekly scheduled job builds each tenant's report for the last full week and hands it to the owner through a delivery port that fails closed while no owner channel exists.

## What was already there
- `ActionPolicyStore.self_approved_report` (ERP-033, #306) decoded the whole append-only journal in Python, then filtered (the #306 re-review measured 3.05 s and 262.6 MiB for an empty report over 100,000 unrelated rows).
- No owner-delivery channel in the engine (no mail or notification code under `apps/engine/`), no production wiring of `ActionPolicyStore` (only tests build it), and no `tenant_role_holders` resolver. The site's tenant comes from provisioning config (`frappe.conf["tenant_id"]`, checked by `record_events._site_tenant`).

## Design
- Filter columns are SQLite VIRTUAL generated columns computed from each stored JSON snapshot (`action_policy_store.py`, `_REPORT_COLUMNS`): `report_tenant_id`, `report_self_approved` (allow and flagged) and `report_decided_ms` (epoch milliseconds), with one index on the three. Added on open with `ALTER TABLE ... ADD COLUMN ... GENERATED ALWAYS AS (...) VIRTUAL` inside `BEGIN IMMEDIATE`, so several workers opening an old file migrate it once.
- Existing rows: covered at migration. Building the index computes the columns for every row already in the file; no row is updated, so the append-only triggers stay exactly as they were (an UPDATE backfill would have needed the no-update trigger dropped). Rows written later by older code are indexed by SQLite on insert too. No read-time fallback path was needed.
- Why generated, not stored, columns: a column can never disagree with its own record, `record()` keeps writing only the snapshot (its INSERT is unchanged from main), and the ERP-023 probe `INSERT OR REPLACE INTO action_policy_audit VALUES (1, '{}')` still names two columns and still hits the append-only trigger (explicit columns broke that test in a first attempt).
- Report (`self_approved_report`): SQL picks this tenant's flagged rows with the time column inside the window widened by 2 ms (SQLite reads instants to the millisecond and rounds), plus this tenant's flagged rows whose instant SQLite cannot read (for example an offset with seconds). Each picked row is decoded and checked again in Python: outside the exact microsecond window it is dropped; a record whose tenant, decision or flag disagrees with its columns raises. Order is by decision time, then append order, as before. Argument checks are unchanged.
- Unreadable rows: a snapshot that is not JSON gets `report_self_approved = -1` (the column expressions check `json_valid` first), so opening an old file with such a row still works (admissions are not blocked; without the guard the index build failed with "malformed JSON") and every report still raises on it, as on main. A JSON row that cannot be decoded raises only when it is a candidate for that tenant's report; on main any such row anywhere failed every report.
- Every open now takes a `BEGIN IMMEDIATE` write lock briefly, even when nothing needs migrating, so an open can wait for a concurrent `record()` (default 5 s busy timeout).
- Job (`guarded_apply/self_approval_review.py`): `review_window(now)` is the last full week, Sunday 00:00 UTC to Sunday 00:00 UTC, so every run within a week gives the same window. `deliver_reviews(store_path, tenants, delivery, clock)` refuses a missing journal file (a fresh empty file would read as "nothing self-approved"), builds one review per tenant, requires `deliver()` to return exactly `True`, tries every tenant and then raises `ReviewDeliveryError` if any failed. It writes no journal rows (a test compares every table and the schema before and after); when the job is the first to open an old file, opening it adds the generated columns and the index.
- Scheduled entry `deliver_scheduled_reviews`, registered under `scheduler_events["weekly"]` in `hooks.py`: background job only; the tenant is the site's provisioned tenant, never an argument; no `action_policy_store` configured means the site keeps no journal, so it returns 0; a configured journal with a delivery not in `_REVIEWED_DELIVERIES` (empty today), a missing journal or a failed delivery raises, so the run shows as a failed job.

## Files touched
- apps/engine/change_engine/change_engine/guarded_apply/action_policy_store.py: generated columns and index on open, `_decode_audit` (single decode path, counted in tests), indexed `self_approved_report`.
- apps/engine/change_engine/change_engine/guarded_apply/self_approval_review.py: new; review window, delivery port, job, scheduled entry.
- apps/engine/change_engine/change_engine/hooks.py: `scheduler_events["weekly"]` entry only.
- apps/engine/change_engine/change_engine/tests/test_erp_034_self_approval_review.py: new, 26 tests.

## Tests run
- Before the change: ERP-023, ERP-029 and ERP-033 files 203 passed.
- After: ERP-023, ERP-029, ERP-033, ERP-034 and ERP-009 files 284 passed (26 new); ERP-033 and ERP-034 files also pass on a second SQLite version (3.45.1 as well as 3.50.4). Files that read `hooks.py` (ERP-009, ERP-020, CE-SEC-003, SEC-004 live helpers, CE-SEC-005 real bench) pass or skip without a bench.
- New tests cover: decode counter (only the two matching rows of 122 are decoded), query plan (all three branches SEARCH the new index, no SCAN), same rows as the old algorithm over 400 mixed rows (tenants differing by case or a trailing space, four offsets, sub-millisecond times, rows written by old code), tenant A never sees tenant B (including a NUL-suffixed id), half-open bounds to the microsecond across offsets, an old-schema file opened by 8 workers at once (old rows indexed, append-only triggers intact, generated columns not writable), a non-JSON old row fails the report but not the store, a record that disagrees with its column raises, the weekly window, one review per tenant including an empty one, a port that raises or returns None, False, "accepted" or 1 fails the job after the other tenants are tried, missing journal or no tenants refused without creating a file, and the scheduled entry's fail-closed cases.
- Mutation check on the final code: 18 mutants each fail at least one test (no unreadable-row branch, no `json_valid` guard, no SQL tenant filter, no SQL time filter, no exact window, no unreadable-instant branch, no disagreement check, time margin 0, 1 or -1, flag ignoring self-approval, order by append only, weak acknowledgment, no journal-file check, stop at the first failed tenant, tenant not from site config, no reviewed-delivery check, week anchored on Monday).

## Timing
Same scenario as the #306 re-review: an empty report for tenant-a over 100,000 unrelated self-approved allows of tenant-b, all written through main's `record()`. Same file and machine for both, system Python 3.12.3 with SQLite 3.45.1; #306's 3.05 s came from another machine.

| Code | Report wall time | With tracemalloc | tracemalloc peak | Rows decoded |
|---|---|---|---|---|
| main (82788100) | 3.91 s, 4.04 s | 14.02 s to 14.31 s | 191.0 MiB | 100,000 |
| ERP-034 | 0.5 ms | 0.6 ms to 0.8 ms | under 0.01 MiB | 0 |

- First open of the 100,000-row file by ERP-034 code (adds the columns, builds the index over the old rows): 0.52 s to 0.55 s, once. Later opens: 1 ms.
- Write cost: 300 `record()` calls after migration average 12 ms on both main and ERP-034 (the commit's disk sync dominates; index upkeep is not visible).
- Rows written before ERP-034 are indexed at migration, so no read-time cost remains for them.

## Not built (open wiring)
- An owner-delivery channel: nothing in the engine reaches the owner. It needs the `tenant_role_holders` resolver (to find the owner) and a delivery service, likely in the gateway or Operate (Eldon's lane). Until one is reviewed and added to `_REVIEWED_DELIVERIES` and set as `self_approval_review_delivery`, a site that configures `action_policy_store` gets a failed weekly job.
- The `action_policy_store` site-config key is new: whoever wires the enforcer must use the same key, or the weekly job reads the site as having no journal and returns 0.
- A missed scheduler run loses that week's report, and a re-run delivers it again; the port is required to ignore a repeat of the same (tenant, since, until). A catch-up watermark would need stored state outside this read-only job.
- Tenant id match: the job reports the site's provisioned `tenant_id` (letters, digits and underscore only), and the report matches journal rows byte for byte. The resolver that will fill `ActionRequest.tenant_id` must write exactly that id; if the two ever differ, the owner gets an empty "nothing self-approved" review every week. Every enforcer test today uses `tenant-a`, which the site check would reject.
- SQLite in the engine image: UNVERIFIED (the image is pinned by digest in infra/dev/docker; not inspected). Generated columns need 3.31, built-in JSON 3.38; an older SQLite fails loudly on open. The 2 ms margin is reasoned for both rounding behaviours (newer versions clamp fractions at .999 s, older ones round), but tested only on 3.45.1 and 3.50.4.
- Week anchoring (Sunday 00:00 UTC) and delivering empty reports are defaults chosen here; the founders may prefer a different period or local midnight.

## Decisions
- None needing an ADR in my judgment; the rule is Q-41/Q-563 as resolved and the change keeps the report's contract. Review tier: Tier 3 (tenancy and policy enforcement, ADR-0035), with a RULES 42 security review.

## Tokens or cost
Unknown.

## Next step
Cross-model security review and Eldon's Tier 3 line-by-line review; add the new test file to the ERP-023/029/033 step in `.github/workflows/tests.yml`; plan rows for the owner-delivery channel and the `tenant_role_holders` resolver.

## Fix round 1
Eldon's review (Claude Sonnet, REQUEST_CHANGES at 5b38dca8) and the earlier RULES 42 review. Builder: Claude Opus 5.5 (the author), security task; advisor calls: 2. Paths below are under `apps/engine/change_engine/change_engine/`.

### What changed
- Finding 1, fail-open on a wrong or emptied journal: new `ActionPolicyStore.open_read_only` (`guarded_apply/action_policy_store.py:188-209`) opens the file with SQLite `mode=ro`, raises unless the audit table has all three report columns, runs no DDL and keeps `mode=ro` for every later query, so any write fails. `deliver_reviews` uses it instead of the full constructor (`guarded_apply/self_approval_review.py:70`; docstring `:59-61`). A 0-byte file, an unrelated database, a file that is not SQLite and a journal from before ERP-034 that no worker has migrated all raise and stay byte for byte unchanged. This replaces the Design line above saying the job migrates an old file when it opens it first: it never does now.
- Finding 2, NUL in a tenant id: `record()` raises before connecting when a decision other than deny carries a tenant id containing NUL (`action_policy_store.py:215-218`). A denial with such an id is still journaled (its flag column is 0 on every SQLite version, so it is never a report candidate). `record_outcome` refuses NUL before writing (`:327-328`), and `self_approved_report` refuses it in its argument check (`:288-289`). Only NUL is refused, as the enforcer's identifier rule refuses no other control character.
- Finding 3: the `self_approved_report` docstring now says a non-JSON row always raises and a JSON row that cannot be decoded raises only when it is a candidate for that tenant (`:281-286`).
- Item 4(c), `_site_tenant` against journal tenant ids: no change. ADR-0099 (tenant id format) is Proposed, not Accepted, and ERP-039 (`doing`) owns aligning the emitter's pattern with it; no accepted rule or shared engine validator exists to reuse.

### Tests
- `tests/test_erp_034_self_approval_review.py`: `test_tenant_a_never_sees_tenant_b` no longer writes a NUL id (`:108`); new `test_nul_tenant_id_is_refused_before_any_write` (`:122`, row counts of all four tables unchanged, no reliance on how `json_extract` treats NUL); new `test_job_refuses_a_file_that_is_not_a_current_journal_and_leaves_it_unchanged` (`:264`, four file kinds, bytes and directory listing unchanged); the delivering test also compares file bytes (`:236`).
- ERP-023, ERP-029, ERP-033 and ERP-034 files: 234 passed on Python 3.12.3 with SQLite 3.45.1, and 234 passed inside the pinned engine image (Python 3.11.18, SQLite 3.40.1, the version where the NUL defect showed), checkout mounted read-only, no network.
- Mutation checks, each reverted afterwards: the job back on the full constructor (4 failed), a table-only journal check (1 failed, the old-schema case), and removing the NUL guard in `record()`, `record_outcome` or the report (1 failed each).

### Known limit
- An allow row with a NUL tenant id written before this fix (or straight into the file) still makes that tenant's report raise on SQLite 3.40.1. That fails closed (a blocked report, not a leak); `record()` can no longer write one.
