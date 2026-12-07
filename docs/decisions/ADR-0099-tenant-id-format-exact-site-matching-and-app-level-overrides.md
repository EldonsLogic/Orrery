# ADR-0099: Tenant id format, exact site matching and app-level engine overrides

Status: Proposed
Owner: partner
Approved by: pending (security review by a different model, then both founders line by line; Tier 3 under ADR-0035 item 1 and RULES 42, because it touches tenancy)

Plan ID: SEC-021. Internal document: it names the engine (ADR-0016). `CE/` means `apps/engine/change_engine/change_engine/`. Repo line numbers are at main `2ae443dc`. Upstream line numbers are at the engine tag `v15.126.0` (our pinned version, `infra/dev/docker/verify_dev_bench.py:22`; the packaged commit is UNVERIFIED, so the tag stands in for it), read through the GitHub API on 2026-12-07. Items marked **(P)** are choices this ADR proposes. Everything else restates code, an open PR or a founder decision.

## Context
- **Founder decision (partner, 2026-12-07), verbatim:** "3. Yes widen paths, strict pattern, refuse uppercase, no contract change (ask Eldon for his next contract version), ERP-039 after #575 merges. 4. One short ADR covering tenant id format, exact site matching and app-level overrides; own PR; #575 merges after it; RQ Worker and failed-registry fixes as the next SEC-021 slice."
- **RULES 42** needs an ADR for any tenancy change.
  - ADR-0006 (Accepted) sets one site per tenant and says nothing about background jobs or engine overrides.
  - ADR-0069 (Proposed) item 3.1 names SEC-021 only for canonical hostname validation.
  - Risk R-032 (`docs/risks.md:41`) names the exact `f"{site}::"` fix, but a risk entry is not a decision.
- **Four tenant id grammars exist on main today:**
  - **Strict**, in the runtime backend and the endpoints: `^t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]$` (`CE/adapter/frappe_backend.py:73`) and the same pattern at `CE/api/endpoints.py:2239`. Both are applied with `fullmatch` (`frappe_backend.py:137`, `:149`, `:175`; `endpoints.py:1399`, `:2255`).
  - **Contract**, looser: `^(t_[a-z0-9_]{3,63}|platform)$` (`CE/adapter/contracts_support.py:142`, `contracts/engine-adapter/common.schema.json:11`), and `^t_[a-z0-9_]{3,63}$` (`contracts/business-operations.schema.json:12`).
  - **Event emitter:** `[A-Za-z0-9_]{1,64}` (`CE/adapter/record_events.py:45`, used at `:210` and `:316`). It accepts uppercase and does not require `t_`.
  - **Provisioning:** `^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$` (`scripts/provision_tenant_site.py:72`). It uses hyphens, has no `t_`, and lower-cases the input before checking it (`:236`), which silently remaps a mixed-case id. It forbids `_`, and the strict grammar requires `t_`, so today no id passes both.
- **Q-311** asks which tenant id format is canonical (`docs/open-questions.md:274`). Eldon's answer is in open PR #374 (head `43adc28f`, not yet merged): the Contract 4 envelope format, lowercase, with the host label derived by replacing `_` with `-`, "only compared, never parsed back". ADR-0073 (Proposed) assumption B1 restates that answer.
- **The R-032 leak.** The engine names every job `<site>::<id>` (upstream `frappe/utils/background_jobs.py:569-574`). The RQ Job list filter keeps `j.startswith(site)` with no separator (upstream `frappe/core/doctype/rq_job/rq_job.py:188`). So site `acme` lists the job kwargs and tracebacks of `acme2` and `acme.sa`. The whitelisted `remove_failed_jobs` (`rq_job.py:218`) uses the same filter and deletes the failed jobs of those prefix-twin sites. Single-job access is already exact upstream: `for_current_site` checks `f"{frappe.local.site}::"` (`rq_job.py:181-182`, called at `:33`, `:68` and `:236`).

## Decision
### 1. Tenant id format
1.1 A tenant id is a string that matches `^t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]$` as a **whole string** (`fullmatch`). That means 5 to 63 characters, starting with `t_`, then a lowercase letter or digit, with no trailing `_`. Interior `__` is allowed by this pattern, and this ADR records that rather than tightening it. `platform` is not a tenant id.
1.2 The site host label is the tenant id with every `_` replaced by `-`; the site name is `<label>.<domain>`. The label is at most 63 octets and never ends in `-`. It cannot have `--` at positions 3 and 4, because the third character is never `_`. Per Q-311 the label is only compared, never parsed back into a tenant id. The remaining parse-back in `_tenant_of_site` (`CE/api/endpoints.py:2244-2255`) is ADR-0073's to remove.
1.3 Input that does not match is **refused**. Nothing is normalised first: no lower-casing, trimming, Unicode folding or Punycode conversion. This applies to uppercase in particular, everywhere a tenant id enters our code. This rule governs tenant ids. Request host names are PLT-003's.
1.4 Every id the strict pattern accepts is also accepted by the contract pattern. So the contracts stay as they are (Eldon's lane, no contract change in this ADR). The next contract version should adopt the strict pattern, and we will ask Eldon to include it.
1.5 ERP-039 brings provisioning (`scripts/provision_tenant_site.py:72`, `:236`) and the event emitter (`CE/adapter/record_events.py:45`) into line with 1.1 to 1.3, after PR #575 merges. Until then, those two grammars stay as they are on main. This ADR does not change them.

### 2. Exact site matching
2.1 Any code that decides whether an engine job, queue entry, registry entry or worker belongs to a site matches the exact `<site>::` prefix. A bare `startswith(site)` is never used.
2.2 **(P)** The predicate fails closed. It matches nothing when the site is missing, is not a string, is empty or contains `::`, and it never matches an id that is not a string or lacks the separator. PR #575 at `4b2f72d9` implements it as `site_job_ids` in `CE/rq_job_scope.py`, standard library only.
2.3 Canonical hostname validation (PLT-003) and gateway route blocking (PLT-024) stay as **defence in depth only**. A site-naming rule that avoids prefix collisions does not replace 2.1, because custom domains (`acme.sa`) recreate the prefix twin.

### 3. App-level overrides of engine behaviour
3.1 SEC-021 fixes upstream engine defects through the engine's own extension hooks in our app (`override_doctype_class`, `override_whitelisted_methods` in `CE/hooks.py`). Upstream code is not patched, forked or monkey-patched. PR #575 at `4b2f72d9` does this for RQ Job: `SiteScopedRQJob` overrides `get_matching_job_ids`, `get_list` (which rechecks every fetched id) and `get_count`, and a replacement `remove_failed_jobs` keeps the System Manager check and deletes only this site's exact ids.
3.2 **(P)** An override is allowed only when **all** of these hold:
- it fixes a confirmed tenant-isolation or security defect in the pinned engine version;
- it uses a documented hook point, not an import-time replacement;
- it only narrows what the caller can see or do, never widens it, and keeps upstream permission checks;
- it fails closed;
- it stays thin, with no business logic, per ADR-0080 point 2.
3.3 **(P)** Each override is tested at three levels:
- a unit test that the hooks resolve to our code;
- a real-bench test in both directions, with a positive control;
- the SEC-004 live three-site suite (`.github/workflows/sec-004-live-isolation.yml`).
That suite runs only on schedule or `workflow_dispatch`, so each override PR needs a dispatch on its own head. For #575, workflow run 47772079215 (`workflow_dispatch`, head `4b2f72d9`) passed.
3.4 **(P)** Each override is checked again on every engine version bump. It is removed once the upstream fix ships in the pinned version, and the hooks-resolve test is updated at the same time.
3.5 **(P)** Each confirmed upstream defect is reported upstream through the upstream project's security channel, because it is a cross-tenant leak. **Status: not filed as of #575 head `4b2f72d9`.** Filing it is an action for the founders (an external action), not a precondition for #575.
3.6 **(P)** An override protects only sites that have our app installed. Every ERP-003 tenant site must have it, and a site without it is out of policy.

### 4. Next SEC-021 slice (not in this ADR's PR, not in #575)
- **RQ Worker doctype.** Upstream `frappe/core/doctype/rq_worker/rq_worker.py:90` checks `current_job.startswith(frappe.local.site)` with no `::`, so a site's worker list shows a prefix twin's current job id. It also shows bench-wide worker metadata to every tenant's System Manager, because `get_list` returns every worker (`rq_worker.py:49-62`). Fix it by the same override pattern (3.2). The ERP-020 route guard blocks the route today.
- **Failed-job registry cap.** Upstream `frappe/utils/background_jobs.py:616` `truncate_failed_registry` trims each queue's failed registry bench-wide, so one tenant's failures can evict another tenant's failed jobs. This is an availability and forensics issue, not a prefix bug.
- Still open under SEC-021 after #575: PLT-024 gateway blocking, PLT-003 hostname validation, and the combined three-site live run with the ERP-020 guard on.

## Alternatives rejected
- **Lower-case or normalise ids on input:** this silently remaps one tenant onto another's spelling (Q-311 rejects silent remapping), and it hides caller bugs.
- **Adopt the contract's looser pattern:** a 65-character id gives a host label over 63 octets, a trailing `_` gives a trailing `-`, and `t___x` gives `t---x`, which puts `--` at positions 3 and 4. None of these is a valid or safe label.
- **Change the contracts now:** that is Eldon's lane and needs a contract version. The strict pattern is already a subset, so nothing breaks while we wait.
- **Rely on a site-naming rule or hostname canonicalisation alone:** custom domains recreate prefix twins (R-032).
- **Patch or fork the engine:** every upgrade would have to carry the patch forward, and the hooks already cover it.
- **Wait for an upstream fix:** the leak is live, and the fix date is unknown.
- **Only block the routes at the gateway (PLT-024):** a single control, and in-process callers still reach the controller.

## Consequences
- One tenant id rule for runtime code. Provisioning and the emitter converge in ERP-039, and the contracts in Eldon's next version. Today the provisioning and strict grammars are disjoint (no id passes both), so ERP-039 renames the dev and live-suite tenant ids and must land before the app is installed on any tenant (PLAN ERP-039).
- Every engine version bump gains an override re-check step (3.4).
- #575's open items stay under SEC-021: R-032 text update, RQ Worker, failed-registry cap, PLT-024, PLT-003, and the guard-on three-site run.
- **Ordering (founder decision):** this ADR goes in its own PR, "#575 merges after it", and ERP-039 follows #575.

## Links
- ADR-0006 (site per tenant), ADR-0016 (invisible engine), ADR-0035 (review tiers), ADR-0069 item 3.1 (hostname validation), ADR-0073 assumption B1 (Q-311), ADR-0080 point 2 (thin engine apps), ADR-0083 (in-process app licence).
- Q-311 (`docs/open-questions.md:274`; answer in open PR #374). R-017 and R-032 (`docs/risks.md`). PLAN rows SEC-021, ERP-039, PLT-003, PLT-024.
- PR #575 (open; head `4b2f72d9`). Upstream sources at `v15.126.0`: <https://github.com/frappe/frappe/blob/v15.126.0/frappe/core/doctype/rq_job/rq_job.py>, <https://github.com/frappe/frappe/blob/v15.126.0/frappe/core/doctype/rq_worker/rq_worker.py>, <https://github.com/frappe/frappe/blob/v15.126.0/frappe/utils/background_jobs.py> (accessed 2026-12-07).

## Supersedes
None. Edits none of ADR-0006, ADR-0069 or ADR-0073.
