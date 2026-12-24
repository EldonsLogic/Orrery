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
