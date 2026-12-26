# Release checklist (tenant environment)

Status: draft
Owner: unassigned
Gate: G1 (deploy and rollback process; see [../GATES.md](../GATES.md))

## Purpose
Ship a release of the platform to a tenant environment (staging first, then production) with every automated check, review and recovery step recorded. Use it for each release; tick each box or write why it does not apply.

## Preconditions
- The release is a merged PR on `main`, built from a commit that CI has tested.
- The release owner is named in the release log entry.
- Rules: [../../AGENTS.md](../../AGENTS.md) (review tiers, lanes, no direct pushes to `main`), [../security/hosting-rules.md](../security/hosting-rules.md) (PR, CI, staging, approval, prod).

## Pre-release

### Checks and gates
- [ ] CI is green on the release commit: `ci.yml` (docs, secret scan, repo hygiene, lanes, trail), `tests.yml` (service tests, contract checks, `web` tests), `web.yml` (lint, `check:tokens`, typecheck, tests, build), `audit.yml` (pip-audit and SBOM).
- [ ] Eval gate passed: `python3 -m evals.gate` (the `Eval harness` job in `tests.yml`). Thresholds and baseline are in `evals/gate/`; see [../../evals/README.md](../../evals/README.md). A drop in any `agent_behaviour` category blocks the release.
- [ ] Repo checks pass locally: `python3 scripts/check_docs.py`, `python3 scripts/check_repo_hygiene.py`, `python3 scripts/scan_secrets.py`.
- [ ] Phase or gate exit run recorded if this release closes one: `python3 scripts/phase_exit_check.py --phase <name>` and the session log with its `Phase exit:` header (see [../GATES.md](../GATES.md)).

### Review
- [ ] Review tier recorded for the PR per [ADR-0035](../decisions/ADR-0035-risk-tiered-review.md). Tier 2 has one review by the other founder or a different model. Tier 3 has human line-by-line review; once ADR-0164 is Accepted and on `main`, it has the two reviews, the approval and the decision of both founders instead (its points 1 and 3). The parts in [../security/off-until-checked.md](../security/off-until-checked.md) are off, or have their check on record.
- [ ] Security review done for every Tier 3 change and for any change touching auth, tenancy, contracts or compliance (RULES 42, [../../SECURITY.md](../../SECURITY.md)). Rigid-zone code follows [ADR-0031](../decisions/ADR-0031-rigid-zone-code-authorship.md).
- [ ] Ledger, tax, e-invoice and payroll logic is deterministic code, not AI-written, and was reviewed by a human (AGENTS.md principle 3); once ADR-0164 is Accepted and on `main`, its points 1 and 3 take the place of that review, and a real customer still waits for the outside check of point 2.

### Data and schema
- [ ] Migrations and DDL plan reviewed: run the adapter `plan()` dry run ([../architecture/engine-adapter.md](../architecture/engine-adapter.md)) on a copy of the tenant and attach the list of DDL, schema and data changes and risk flags to the release log.
- [ ] Destructive operations in the plan are listed, justified and have a restore point (see the backup step below).
- [ ] Apply is journaled and recoverable (ADR-0028). Any `recovery_required` path is covered by [adapter-recovery-required.md](adapter-recovery-required.md).

### Licences, language and brand
- [ ] Licence register updated for every new or upgraded open-source component (LEG-004, row in [../PLAN.md](../PLAN.md)).
- [ ] Arabic and English strings complete: no hard-coded user-facing strings, every string through i18n (principle 4).
- [ ] RTL check passes: `pnpm check:rtl` in `web/` (also run by `pnpm lint`). Layout checked in RTL at phone width.
- [ ] Tokens only: `pnpm check:tokens` passes; no new hard-coded colours or fonts ([ADR-0014](../decisions/ADR-0014-theming-and-tenant-branding.md)).

### Engine invisibility (ADR-0016)
- [ ] Engine invisibility crawl run against the staging build: `python3 infra/invisibility/crawler.py --base-url <staging-url>` exits 0. Markers are in `infra/invisibility/markers.json`.
- [ ] Manual check of new text, PDFs, emails, error messages, API paths, headers and cookies for "Frappe", "ERPNext" or engine paths ([ADR-0016](../decisions/ADR-0016-engine-invisibility.md), [ADR-0029](../decisions/ADR-0029-engine-disclosure-wording-and-saas-only.md)).

### Compliance fields
- [ ] ZATCA (Saudi Arabia) and UAE e-invoicing fields are unchanged, or any change was reviewed against [../compliance/e-invoicing.md](../compliance/e-invoicing.md) and [../compliance/country-matrix.md](../compliance/country-matrix.md) and signed off by the compliance owner.
- [ ] VAT, WPS and PDPL-related fields are unchanged, or reviewed as above ([../compliance/regulation-watch.md](../compliance/regulation-watch.md)).

## Release

### Staging first
- [ ] Deploy to staging only, from the tested commit. Staging holds synthetic or anonymised data only ([../security/hosting-rules.md](../security/hosting-rules.md)).
- [ ] Staging smoke tests pass (see below) and the invisibility crawl passes on staging.
- [ ] Approval recorded before production (founder sign-off in the PR or release log).

### Backup
- [ ] Tenant backup taken and verified before the production apply. The backup and restore runbook is listed in [README.md](README.md) as G3 and does not exist yet; until it does, record the backup location and checksum in the release log.

### Rollout
- [ ] Roll out to production per tenant or per site in a stated order, one at a time. Record each tenant's version pin.
- [ ] Flag categories: a build that moves a flag into `money` (from `rollout`, or from another restricted category such as `compliance`) cannot be rolled back, because the previous build cannot start where flags are evaluated and the store refuses to move a flag out of `money`. Ship any such promotion in its own release ([money-kill-release.md](../security/money-kill-release.md), Honest limits).
- [ ] Watch each site's apply result. A `recovery_required` or `failed_clean` outcome stops the rollout.

### Smoke tests (production, after each site)
- [ ] Sign in with a test account for each role in use (owner, accountant, sales).
- [ ] Open the chat and one approval in the human review queue ([ADR-0049](../decisions/ADR-0049-human-review-queue.md)).
- [ ] Arabic and English views both render in RTL and LTR.
- [ ] Create and read back one test record; confirm it appears in the audit trail.

## Post-release

### Monitoring
- [ ] Error rate, failed applies and `recovery_required` count watched for the first working session after rollout.
- [ ] Gateway and model fallback behaviour checked (model/provider switch runbook is listed in [README.md](README.md) as G2 and does not exist yet).
- [ ] Incidents raised per [../security/incident-response.md](../security/incident-response.md).

### Rollback criteria
Roll back if any of these hold:
- [ ] Any smoke test fails and cannot be fixed within the rollout window.
- [ ] Any site shows `recovery_required` after apply.
- [ ] Any engine invisibility or compliance-field regression is found.
- [ ] Any eval or agent_behaviour regression is seen in production traffic.
- [ ] Data loss or cross-tenant access is suspected: stop the rollout, treat as a security incident.

### Rollback steps
- [ ] Stop the rollout. Pin affected sites to the previous version.
- [ ] Restore from the pre-release backup if data was changed. Follow the restore rules in [../security/data-retention.md](../security/data-retention.md).
- [ ] Clear `recovery_required` on any site using [adapter-recovery-required.md](adapter-recovery-required.md). Do not re-run a blind apply.
- [ ] Re-run smoke tests on the rolled-back version.

### Log entry
- [ ] Session log written (`python3 scripts/new_log.py --author <eldon|partner> --tool <tool> --slug release-<id> --ids <PLAN-IDs>`) with: version, commit, tenants and order, DDL plan reference, backup reference, smoke result, any rollback, and open items.
- [ ] Manual steps logged in [exceptions-register.md](exceptions-register.md).
- [ ] Open questions or risks added to [../open-questions.md](../open-questions.md) or [../risks.md](../risks.md).

## Once: when ADR-0164 is Accepted and on `main`
For the check of [../security/off-until-checked.md](../security/off-until-checked.md). Settings 1 and 2 are the ones in [ADR-0164](../decisions/ADR-0164-risky-changes-off-until-an-outside-check.md), and Eldon makes them, in this order.

### First checks
- [ ] The `main-guard` run on the merge commit is green. The read lines of both founders have to match the merged files.
- [ ] Push to one ordinary open PR: its `pr-log-gate` is green. A re-run is not enough, because it uses the old workflow file.
- [ ] Setting 1, first half: allow `pull_request_target` for `off-until-checked.yml`. Edit the title of one open PR and see `off-until-checked` pass, with no `startup_failure`.
- [ ] Open a draft PR that changes the list and see `off-until-checked` red. Close it.
- [ ] Setting 1, second half: only now make `off-until-checked` a required check. PRs that are already open get it at their next push or edit.
- [ ] Setting 2: administrators no longer skip the rules. See at once that an administrator can still edit the rules; if not, there is no way back from a broken check.

### Way back
Both ways need only the list of required checks in GitHub's settings, so they also work after setting 2, as long as an administrator can edit the rules. Tried on a copy on 2026-12-25, with the steps of the real workflow files; GitHub's settings page itself was not part of that trial.

**Revert:**
1. If `off-until-checked` is required, take it off the list first. It judges the revert too, and the revert changes guarded files.
2. Open the revert PR and add a new session log to it. Without one its `pr-log-gate` is red; with one it passes, because the revert removes the steps. If the script has changed since the merge, the revert has a conflict: delete the script in that PR. If a repair also changed its test, delete `scripts/tests/test_check_off_until_checked.py` too, or the required `python-tests` fails on the import.
3. Merge. `off-until-checked` stays off the list, because it no longer exists.

**Repair:** if the script itself is broken, `pr-log-gate` runs that broken copy too, and both checks are red on the repair.
1. Take `off-until-checked` and `pr-log-gate` off the list, for this one PR. Nothing else merges until step 5.
2. The repair PR changes the script and leaves the step in `ci.yml`: a test demands that step, and the required `python-tests` turns red without it. It needs the read lines of both founders. The broken copy cannot print them, so get them on the repair branch: `python3 -I scripts/check_off_until_checked.py --pr HEAD --main origin/main`.
3. See that in `pr-log-gate` only the last step is red and that every other required check is green. Merge.
4. When the old script cannot run, the `main-guard` run of this merge is red once and opens an issue, because it uses the copy from before the push. Then nothing has checked the read lines yet. Before you close the issue, run the repaired script on `main` and see it pass: `python3 -I scripts/check_off_until_checked.py --guard --base <main before the merge> --head <merge commit>`.
5. Push to one open PR, see both checks green, and put both back on the list. See that the required list shows all of them again and write it in the session log: the eight of 2026-12-25, `pr-log-gate` among them, and `off-until-checked` as the ninth once setting 1 is made. Nothing else notices a check that was not put back.
