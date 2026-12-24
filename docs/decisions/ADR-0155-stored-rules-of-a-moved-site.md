# ADR-0155: Stored rules of a restored, copied or renamed site are refused until an operator moves them

Status: Proposed
Owner: partner
Approved by: pending. Both founders open; Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on the ERP-022 run findings PR. Tier 3 (tenancy).

Plan ID: ERP-022.

## Context
In the ERP-022 run (step 11c) a site copied under a new name lost its discount rule without a word. Each site has its own database, and stored rules are keyed by site name (`uq_site_policy (site_id, policy_id)`, `patches/ce_sec_003_create_policy_tables.py:33`). Reads filtered on the current site found nothing, so only the built-in Tier 0 rules applied. The same happens after a restore or a rename. Paths below are under `apps/engine/change_engine/change_engine/`; line numbers are those of the PR that adds this record.

## Decision
1. **Refuse.** A read refuses with `PolicySiteMismatchError` (a `PolicyStoreError`, `guarded_apply/policy_store.py:59`) when the rules table holds a row under another site id:
   - for the doctype being read (`get_policies`, `:237`), or every doctype when none is given;
   - for the policy id (`get_policy`, `:181`). `save_policy` and `delete_policy` go through `get_policy`, so the adapter can no longer quietly re-create the rule (`adapter/frappe_backend.py:658`).

   Active or inactive rows count, also when this site holds rows too (`_foreign_sites`, `:151`). Another doctype's rows do not block, so logins keep working. Migrate is affected in one case. The discount patch (`patches/erp_030_net_total_discount.py:13`, in `never_skip_patches`, `hooks.py:64`) already counts as run in a copied database. It runs again only if the database predates it, and then it stops the migrate on the moved site: that too is a refusal. The enforcer's catch stays: `allowed=False` with id `POLICY_STORE_UNAVAILABLE` for validate, submit and update after submit (all go through `_evaluate_stage`).
2. **Plain reason.** The person reads one sentence in English and Arabic from `i18n/policy_site_mismatch.json`: the company's rules need a check by support after a move. It has no site name, no command and no engine name (ADR-0016), and the Arabic is marked not yet reviewed by a native reader (ADR-0033). See `_store_refusal_reason`, `guarded_apply/policy_enforcer.py:41`, used at `:602`. Every other store failure, and a missing or broken text file, keeps the generic text. The old site name and the repair command go to the server log only (`policy_store.py:167`).
3. **No rows at all: unchanged.** A new site has no stored rules and gets the built-in ones. The adapter then writes the discount rule. What this leaves open: a site restored from a backup whose rules table is empty, or whose rows were deleted, looks exactly like a new site. Nothing refuses, and the adapter re-creates only the discount rule. Any other rule the owner had set is gone without a word. Closing that needs a record outside the site's own database of which rules a site should have; not decided here.
4. **The operator command** is `rekey_site_policies(from_site, actor, on_conflict)` (`policy_store.py:604`). Run by hand: `bench --site <site> execute change_engine.guarded_apply.policy_store.rekey_site_policies --kwargs "{'from_site': '<old>', 'actor': '<name>'}"`.
   - **Who may run it:** anyone with shell access to the bench host. `actor` is self-declared text, not an identity check.
   - **Where it never runs:** from a web request (refused at `:619`), at migrate, or from a hook (a test checks that no app code calls it).
   - **What it does:**
     - Without `from_site` it only reports.
     - It locks the rows (`:636`). If a second operator, waiting on the lock, finds nothing left, it is refused (`:641`).
     - An identical duplicate is dropped. A differing one is refused, naming the differing fields (`:652`), unless `on_conflict='keep_restored'` or `'keep_current'`.
     - Under `keep_restored` the revision moves past both rows' (`:670`). The report lists rules that end up inactive (`:679`). It does not flag a looser condition or role; both versions are in the audit row.
     - It writes one audit row per policy: `REKEYED`, `REKEY_DROPPED_DUPLICATE`, `REKEY_DROPPED_RESTORED` or `REKEY_REPLACED_CURRENT`. `payload_before` holds the restored row, plus the replaced one under `keep_restored`; `payload_after` holds the survivor.
     - It runs in one transaction: commit at `:694`, full rollback on any error at `:696`.
   - **Rollback after a wrong but real `from_site`:** there is no undo command. Restore the backup, or put rows back by hand from the audit payloads.
   - **Audit history:** earlier history stays under the old site id.

## Alternatives rejected
- Re-key automatically at migrate: it would guess which site is right, with no person accountable.
- Read rows of any site id: one site's rules could govern another site sharing a table.
- Show the real cause to the person: it names the site and the engine (ADR-0016).

## Consequences
- A moved site refuses changes to the affected doctypes until support re-keys. That is intended: refuse, never weaken.
- `api/endpoints.py:3370` still puts `Runtime Policy Violation [POLICY_STORE_UNAVAILABLE]:` in front of the sentence. Hiding that prefix is a separate change in that file.
- Risks and limits. Each was read, not run.
  - **Deployment audit table** (`api/endpoints.py:733`): LIKELY FAILS OPEN after a move. Not traced past the adapter: the operation store was not read.
    - Holds and replay keys are read only under the current identity (`_read_site_ids`, `:2461`). That identity is the tenant id (`_resolve_site_id`).
    - Which moves lose the rows:
      - a default-domain rename changes the tenant id, so all rows are missed;
      - so does a restore into another tenant;
      - a host rename that keeps the tenant id through `site_map` misses only legacy rows under the old host name.
    - Order of steps: restore or rename, then a deploy to a doctype that had a `RECOVERY_REQUIRED` or `PREPARED` row. `is_target_in_recovery_required` (`:930`) counts zero, so the deploy goes ahead; `get_existing_deployment_by_idempotency` (`:956`) misses the old key, so a replay runs again.
    - The tenant-database state copy refuses nothing: `load_site_state` (`adapter/frappe_backend.py:1032`) has no caller outside tests.
    - `_unmapped_site_refusal` (`:2536`) refuses only on the RPC path that builds its own adapter with no resolver. It sees only tenant-pattern ids (`:1411`), so old host-name rows pass there too.
    - A revert's evidence check fails closed (`:1262`).
    - Next step: a plan row for the same refuse-then-re-key rule on this table.
  - **Action-policy SQLite file** (`guarded_apply/action_policy_store.py`): would FAIL OPEN, but is latent.
    - `__init__` creates a missing file empty (`:126`). A database restore carries neither that file nor the `action_policy_store` config key, so reserved requests, idempotency keys and approvals would be lost and a replay admitted.
    - Today no code outside tests builds `ActionPolicyEnforcer` or the outcome reconciler (`guarded_apply/action_outcome_reconciler.py:182`), the two users of the store. `adapter/engine.py:552` refuses when no enforcer is given. The weekly review returns 0 when the key is missing (`guarded_apply/self_approval_review.py:102`).
    - Next step: before that store is wired, refuse a missing file instead of creating it, and record the file path with the site.
- A real MariaDB bench test of refuse, re-key and allowed-again is owed. It needs a case in `infra/dev/docker/run_real_bench_ci.py` and its own fresh bench project.

## Supersedes
none
