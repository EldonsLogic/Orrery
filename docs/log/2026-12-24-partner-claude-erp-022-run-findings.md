# Session log: erp-022-run-findings

Date: 2026-12-24
Author: partner
Tool and model: claude (Claude Opus 5.5, implementation sub-agents of coordinators 259 and 260)
Plan IDs: ERP-022

## Summary
ERP-022 hand-timed run finding 1: a site restored, cloned or renamed under another name lost its stored rules without a word (the discount-off-the-grand-total rule was let through in step 11c). The policy store now refuses, and an operator command re-keys the rows.

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/policy_store.py`: `get_policy` and `get_policies` raise `PolicySiteMismatchError` (a `PolicyStoreError`, so the enforcer's existing fail-closed catch refuses the change) when the policy table holds rows under another site id for that doctype (or policy id; any row when no doctype is given), active or not, including when this site also has rows. The other site and the repair command go to the log only; the exception message is plain (no site name, no command), since it may reach a user (ADR-0016). New operator command `rekey_site_policies(from_site, actor, on_conflict)`, run only by hand with `bench --site <site> execute`: reports without `from_site`; otherwise one transaction with locked rows, re-keys `site_id` and `name`, drops identical duplicates, refuses differing ones unless the operator picks `keep_restored` or `keep_current`, writes one audit row per policy naming the operator and the old site (payload_after is the surviving rule, so revision history stays a list of rules; a replaced rule of this site is kept in payload_before), rolls back on any error.
- `tests/test_erp_022_policy_site_rekey.py` (new, added to tests.yml): 16 tests, one end to end through the enforcer (refused while foreign rows exist, then refused by the discount rule itself after re-key, a ToDo allowed throughout); 5 failed on main before the fix.
- `tests/test_sec_004_cross_tenant_isolation.py`: the two-sites-in-one-table test now expects a refusal for the second site instead of an empty read (deliberate: each site has its own database, so that state is a restore).
- `tests/test_ce_sec_003_security.py`: the revision read is the second query now (the first counts other sites' rows).

## Decisions
- A fresh site with no rows keeps today's behaviour: no stored rules, only the built-in Tier 0 rules apply (the provisioning adapter then writes the discount rule).
- Touches tenancy: ADR-0155 (Proposed, Tier 3) records the rule; the security review (RULES 42) is still owed before merge.

## Tokens or cost
Unknown.

## Coordinator 260 follow-up (same branch)
- `guarded_apply/policy_enforcer.py` and new `i18n/policy_site_mismatch.json`: for `PolicySiteMismatchError` the person reads a plain sentence in English and Arabic (Arabic not yet reviewed by a native reader): the company's rules need a check by support after a move. No site name, command or engine name. Every other store failure, and a broken text file, keeps the generic text; `allowed=False` stays.
- `rekey_site_policies`: refused inside a web request; refused when a second operator finds nothing left after the lock; under `keep_restored` the revision moves past both rows and the audit row carries the survivor's revision; the conflict error names the differing fields; the report lists rules that end up inactive.
- 5 new tests (21 in the file). Each new rule was broken once in a scratch copy and a test caught it (7 breaks).
- `docs/decisions/ADR-0155-stored-rules-of-a-moved-site.md` and one INDEX row.
- No bench test: the CI bench runner (outside this task's paths) keeps a fixed list of cases, and a local run needs its own engine project.

## Next step
ERP-022: coordinator posts the PR (Tier 3: Eldon's line-by-line read and the security review). Follow-up rows proposed for the deployment audit table (fails open after a rename) and the action-policy file (latent), see ADR-0155. A real-bench check of the re-key on MariaDB is still owed.

## Fix round 1 (coordinator 263, review c262: M1 to M3, L1 to L8)
- `rekey_site_policies` now plans every row before the first write. A differing conflict lists each field with the restored and the current value and a short code; `keep_restored` or `keep_current` runs only with that code as `confirm` (a changed row makes it stale). The report lists the differing fields (`differing`). Restored rules that would survive pass `validate_registrable`, the checks `register_policy` uses (a stored tier 0 stays 0), and the name length; otherwise the whole run is refused (M3).
- The audit payloads keep whole rows: name and who and when (L1). The web-request refusal says what it checks (L5).
- Three new guard tests: own site name as `from_site`, a misspelt `on_conflict`, a name over 140 characters (L2).
- `get_runtime_policies`, `register_runtime_policy` and `unregister_runtime_policy` show one text in the person's language through `frappe.throw` and raise `PolicyStoreError` from `i18n/policy_site_mismatch.json` (new `refusal_read` and `unavailable`, Arabic not yet reviewed) and log the original (L3). An unusable text file is logged once (L4). The simulated runtime answers the count query (L7).
- ADR-0155: callers of `load_site_state` and what an empty answer leads to, for every operation; `provision_site` goes ahead as for a new tenant (M1), the rename and restore cases split (M2), one choice covers all conflicts, cancel not covered (L8), plan rows owed (L6).
- 30 tests in the file (9 new); each of 18 fixes was removed once in a scratch copy and a test went red. Related files: 395 passed, 14 skipped.

## Fix round 2 (coordinators 264 and 265; fix-check c263 and Eldon's side's read c265)
- High, `policy_store.py:718`: the re-key built each row's name from the previous row's policy id (one tuple assignment). The name is now made once per row in the planning loop and carried to the write. On a throwaway MariaDB 11.4 the real `rekey_site_policies` showed the review's overwrite was real before the fix: after a three-rule re-key, saving RULE_A changed RULE_B's row (primary key `name` hit first). After the fix all names are `site::policy_id`, the save reaches only its own row, and the identical-then-new and two-replaced-conflict runs succeed; both `FOR UPDATE` reads block a second connection.
- High, `tests/test_ce_sec_005_live_http.py` test_05: rewritten to the new behaviour: rules apply, rows moved to an old site id and name refuse every evaluation with `POLICY_STORE_UNAVAILABLE`, a re-key of two rules gives both their own row names, and the rules apply again. Its body ran on MariaDB 11.4 with the final code (HTTP replaced by an evaluation in the same process) and passed; not run over HTTP on a bench here.
- The test double and the simulated runtime now resolve an upsert as MariaDB does: primary key `name` first, then `(site_id, policy_id)`.
- Eldon's side items 6, 10, 14, 20: the conflict refusal lists restored rules that move in as they are and the code covers them; the report names other old site ids left (`other_sites_left`); "This change was not saved: ..." and "قواعد شركتك" (native review still open); ADR-0155 lines on an older backup, the restore that brings the same row back, the bench test, and the open points with no plan row.
- Open, not fixed here: `provision_site` goes on as for a new tenant when the saved state cannot be read.
- 11 new tests (41 in the file); each was shown red once in a scratch copy without its fix (12 breaks; `from_site == site` alone is an equivalent mutant: `_foreign_sites` already leaves this site out). Related files: 451 passed, 26 skipped; the 16 files using the simulated runtime: 869 passed, 45 skipped.
