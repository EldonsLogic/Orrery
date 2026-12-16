# ADR-0099: Tenant id format, exact site matching and app-level engine overrides

Status: Accepted
Owner: partner
Approved by: the partner, 2026-12-11 ("3. A" on the card "take ADR-0099 to Accepted", answering Eldon's ask on PR #707, comment 7620745439) and the partner line by line, 2026-12-16 (PR #723, comment 7777421651, at `49ee1a79`); Eldon line by line on PR #579 (review 6218277120 at `96e22b46`, then APPROVED review 6218615735 at `f2584389`) and on the later amendments on PR #575 (line-by-line comments 7562726826 at `79956ed7`, 7567345555 at `ba907e30` and 7577109596 at `23520b3c`; APPROVED review 6274797521 at `23520b3c`); security review by a different model on PR #579 (cross-vendor round 1, comment 7476252501, verdict CHANGES, and round 2, comment 7476591578, verdict CHANGES for founder decision; Claude Opus 5.5 and Sonnet 5.5 read for Eldon, review 6218263387); RULES 42 security reviews of the amendments on PR #575, each PASS, all Claude-only with author Claude Opus 5.5 (rounds 7 and 8 by Claude Fable 5.2 at `79956ed7`, comment 7561655432; round 10 by Claude Sonnet 5.5 at `ba907e30`, same-family, comment 7567178614; round 11 by Claude Sonnet 5.5 on `11ebab93` and `23520b3c`, same-family, comment 7576765308). Eldon's approval of the PR that flips this status is his acceptance record. Tier 3 under ADR-0035 item 1 and RULES 42, because it touches tenancy.

Plan ID: SEC-021. Internal document: it names the engine (ADR-0016). `CE/` means `apps/engine/change_engine/change_engine/`. Repo line numbers are at main `2ae443dc`. Upstream line numbers are at the engine tag `v15.126.0` (our pinned version, `infra/dev/docker/verify_dev_bench.py:22`; the packaged commit is UNVERIFIED, so the tag stands in for it), read through the GitHub API on 2026-12-07. Items marked **(P)** are choices this ADR proposes. Everything else restates code, an open PR, a review or a founder decision. In the text below, "the ADR stays Proposed" (amendment of 2026-12-09) and "PR #575 (open; head `4b2f72d9`)" (Links) are as of their dates.

**Amendment, 2026-12-09 (partner decision; the ADR stays Proposed, for Eldon's line-by-line review).** The partner answered the round-7 rule conflict on PR #575 with "yes approve and accept it all and continue" (2026-12-09), accepting three recommended options:
- **D1:** sections 3.1 and 3.2 forbade any load-time replacement of engine behaviour, and round 7 of #575 needs five. They are now allowed only as the exact list in 3.7, each with its reason and its tests. Anything not on that list stays forbidden.
- **D2:** the failed-job registry trim stays in #575 (3.7 item A2), so section 4 no longer lists it as the next slice.
- **D3:** the guarded apply refuses `options` on a virtual field (fixed in #575, round 8). It replaces no engine behaviour, so it is not on the 3.7 list.
- **Round 10 corrections** (Eldon's round-9 review of #575, item 3): 3.7 now says that 3.3 is not met, installs the part A items at start-up in every engine entry (so the A2 text about jobs queued before a deploy holds), adds B7, and names an owner for the Known limit.
- **Round 11 corrections** (Eldon's round-10 review of #575, items 11 and 16 and open point 2): the 3.7 tests that read the source are labelled offline pins, the 3.3 status in 3.7 names no run and no head (so it needs no edit when the SEC-004 run passes), and a stray sentence in the Consequences is back in its bullet.

## Context
- **Founder decision (partner, 2026-12-07), verbatim:** "3. Yes widen paths, strict pattern, refuse uppercase, no contract change (ask Eldon for his next contract version), ERP-039 after #575 merges. 4. One short ADR covering tenant id format, exact site matching and app-level overrides; own PR; #575 merges after it; RQ Worker and failed-registry fixes as the next SEC-021 slice."
- **RULES 42** needs an ADR for any tenancy change.
  - ADR-0006 (Accepted) sets one site per tenant and says nothing about background jobs or engine overrides.
  - ADR-0069 (Proposed) item 3.1 names SEC-021 only for canonical hostname validation.
  - Risk R-032 (`docs/risks.md:41`) names the exact `f"{site}::"` fix, but a risk entry is not a decision.
- **Five of the tenant id grammars on main today:**
  - **Strict**, in the runtime backend and the endpoints: `^t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]$` (`CE/adapter/frappe_backend.py:73`) and the same pattern at `CE/api/endpoints.py:2239`. Both are applied with `fullmatch` (`frappe_backend.py:137`, `:149`, `:175`; `endpoints.py:1399`, `:2255`).
  - **Contract**, looser: `^(t_[a-z0-9_]{3,63}|platform)$` (`CE/adapter/contracts_support.py:142`, `contracts/engine-adapter/common.schema.json:11`), and `^t_[a-z0-9_]{3,63}$` (`contracts/business-operations.schema.json:12`).
  - **Event emitter:** `[A-Za-z0-9_]{1,64}` (`CE/adapter/record_events.py:45`, used at `:210-211` and `:316-317`). It accepts uppercase and does not require `t_`. The same checks also refuse `platform` and any id containing an engine marker (`:46`, ADR-0016), in the envelope and in the site's configured tenant id. The record hook (`:441`) and the drainer (`:545`) both read that configured id.
  - **Provisioning:** `^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$` (`scripts/provision_tenant_site.py:72`). It uses hyphens, has no `t_`, and lower-cases the input before checking it (`:236`), which silently remaps a mixed-case id. It forbids `_`, and the strict grammar requires `t_`, so today no id passes both. A `--site-name` override replaces the default site name (`:268-271`).
  - **Audit store:** `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}` (`services/control-plane/auditstore/ports.py:43`), applied with `fullmatch` (`:93`). It accepts uppercase, `.`, `:` and `-`, does not require `t_`, and allows up to 128 characters. Every id the strict grammar accepts also passes it; the converse does not hold.
- **Q-311** asks which tenant id format is canonical (`docs/open-questions.md:274`). Eldon's answer is in open PR #374 (head `43adc28f`, not yet merged): the Contract 4 envelope format, lowercase, with the host label derived by replacing `_` with `-`, "only compared, never parsed back". ADR-0073 (Proposed) assumption B1 restates that answer.
- **The R-032 leak.** The engine names every job `<site>::<id>` (upstream `frappe/utils/background_jobs.py:569-574`). The RQ Job list filter keeps `j.startswith(site)` with no separator (upstream `frappe/core/doctype/rq_job/rq_job.py:188`). So site `acme` lists the job kwargs and tracebacks of `acme2` and `acme.sa`. The whitelisted `remove_failed_jobs` (`rq_job.py:218`) uses the same filter and deletes the failed jobs of those prefix-twin sites. Upstream `for_current_site` is exact (`f"{frappe.local.site}::"`, `rq_job.py:181-182`). It guards the System Manager single-job actions (`:33`) and the by-id loader (`:68`), and filters the aggregate queued-job list (`:236`). The loader fetches the job before that check, so a foreign id and a missing id raise different errors (`:62-69`).

## Decision
### 1. Tenant id format
1.1 A tenant id is a string that matches `^t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]$` as a **whole string** (`fullmatch`). That means 5 to 63 characters, starting with `t_`, then a lowercase letter or digit, with no trailing `_`. Interior `__` is allowed by this pattern, and this ADR records that rather than tightening it. `platform` is not a tenant id.
1.2 The site host label is the tenant id with every `_` replaced by `-`; the site name is `<label>.<domain>`. The label is at most 63 octets and never ends in `-`. It cannot have `--` at positions 3 and 4, because the third character is never `_`. Per Q-311 the label is only compared, never parsed back into a tenant id. Two parse-backs remain, and both are ADR-0073's to remove: `_tenant_of_site` (`CE/api/endpoints.py:2244-2255`) and `FrappeSiteResolver.tenant_of` (`CE/adapter/frappe_backend.py:163-177`), which `_tenant_of_site` calls when it has the resolver. The resolver's `site_map` collision veto (`frappe_backend.py:131-146`) stays until ADR-0073's binding is active.
1.3 Input that does not match is **refused**. Nothing is normalised first: no lower-casing, trimming, Unicode folding or Punycode conversion. This applies to uppercase in particular, everywhere a tenant id enters the engine app or provisioning. Until a follow-up brings the audit store into line with 1.1 (1.5), 1.3 covers only the engine app and provisioning. This rule governs tenant ids. Request host names are PLT-003's.
1.4 Every id the strict pattern accepts is also accepted by the contract pattern. So the contracts stay as they are (Eldon's lane, no contract change in this ADR). The converse does not hold: a contract-valid or legacy id can still be refused at runtime, so passing the contract never admits an id on its own. The next contract version should adopt the strict pattern, and we will ask Eldon to include it.
1.5 ERP-039 brings provisioning (`scripts/provision_tenant_site.py:72`, `:236`) and the emitter's pattern (`CE/adapter/record_events.py:45`) into line with 1.1 to 1.3, after PR #575 merges. The emitter keeps its `platform` and engine-marker refusals (ADR-0016). **(P)** Provisioning never allocates an id the emitter would refuse: it also refuses any id containing an engine marker (the emitter's own pattern, `:46`). The 1.1 grammar and the contracts do not change. ERP-039 shows that one allocated id passes provisioning, a supported record write and publication. ERP-039 also reconciles the other label-derived ids:
- the direct real-bench runner (`infra/dev/docker/run_real_bench_ci.py:190`);
- the live-suite fixtures (`infra/dev/docker/isolation/run_isolation_suite.py:42-47`), which keep the prefix twin as an explicit synthetic site name, not one derived from its id, so the R-032 tests still exercise a twin.

The audit store's grammar (`services/control-plane/auditstore/ports.py:43`) is not part of ERP-039. A follow-up brings it into line with 1.1 to 1.3: follow-up row to be opened, **owner: open (founder decision)**. Its path is in Eldon's lane (`scripts/lanes.json`).

Until then, these grammars and fixtures stay as they are on main. This ADR does not change them.

### 2. Exact site matching
2.1 Any code that decides whether an engine job, queue entry, registry entry or worker belongs to a site matches the exact `<site>::` prefix. A bare `startswith(site)` is never used.
2.2 **(P)** The predicate fails closed. It matches nothing when the site is missing, is not a string, is empty or contains any `:`, and it never matches an id that is not a string or lacks the separator. The comparison is byte-exact: the matcher does no trimming, case folding, separator rewriting or Punycode conversion, and an error never falls back to a broader match. PR #575 at `4b2f72d9` implements it as `site_job_ids` in `CE/rq_job_scope.py`, standard library only. That version refuses only a site containing `::`, so it must also refuse a single `:` (a malformed site `acme:` would share matches with `acme`).
2.3 **(P)** The site compared is the engine's current site (`frappe.local.site`), never a caller value or a parsed host label. Exact matching only scopes an operation to the right tenant if that site is bound to the right tenant, so:
- a site name is unique across default-derived names (pure functions of the never-reused tenant id, ADR-0040 item 5) and mapped names (`--site-name`, resolver `site_map`), with equivalent host spellings treated as the same name where names are mapped (as `frappe_backend.py:131-146` does), not inside the matcher (2.2);
- a custom domain is a verified alias or a collision-checked mapping;
- no site name on a bench contains `:`. Such a name is refused wherever a name is created or mapped (provisioning `--site-name`, resolver `site_map`, custom-domain mapping), and the admission check (3.6) refuses one too. The matcher's refusal in 2.2 protects only against a malformed current site. It does not stop a well-formed `acme` from matching `acme::x::<id>` (the jobs of a site named `acme::x`) or `acme:::x` (the jobs of a site named `acme:`), because both start with `acme::`. 2.2's refusal stays as the backstop;
- a site name is not reused for another tenant while the shared queues may still hold its jobs;
- once ADR-0073's binding is active, the site's tenant comes from it (its items 1.4 and 1.6), and an absent, stale, ambiguous or mismatched binding fails closed before any read or mutation.

Until then, the resolver's collision veto (1.2) and provisioning's name checks only prevent name collisions. They do not prove that the current site is bound to the intended tenant: a stale mapping after a restore or a move still gives a well-formed site name. #575 does not depend on the binding: it compares against `frappe.local.site` only. Hostname canonicalisation stays with PLT-003, the token-to-host check with ADR-0069 item 3.1, and the binding design and its no-parse rule with ADR-0073 (Proposed). Owners:
- the binding writer and `bind_existing_site`, and so the move to a verified binding: PLAN CE-SEC-017 ("the site binding writer in provisioning, the backend path check, … and `bind_existing_site`"), for the adapter RPC and backend paths;
- enforcing the binding on the queue paths (the RQ Job and RQ Worker controllers and direct queue operations), and the condition under which a tenant site is served before its binding is active: **owner: open (founder decision)**;
- refusing `:` in site names: provisioning already refuses it in `--site-name` (`scripts/provision_tenant_site.py:73`, `:195`). The resolver's `site_map` check (`frappe_backend.py:131-146`) does not, and no custom-domain mapping code was found at `2ae443dc`. Whether the engine itself allows `:` in a site name is UNVERIFIED. Refusing it in `site_map` and in custom-domain mapping: **owner: open (founder decision)**.

This ADR adds no mechanism.
2.4 Canonical hostname validation (PLT-003) and gateway route blocking (PLT-024) stay as **defence in depth only**. A site-naming rule that avoids prefix collisions does not replace 2.1, because custom domains (`acme.sa`) recreate the prefix twin.

### 3. App-level overrides of engine behaviour
3.1 SEC-021 fixes upstream engine defects through the engine's own extension hooks in our app (`override_doctype_class`, `override_whitelisted_methods` in `CE/hooks.py`). Upstream code is not patched or forked. It is not replaced at load time either, except for the replacements listed in 3.7 (amendment of 2026-12-09). PR #575 at `4b2f72d9` does this for RQ Job: `SiteScopedRQJob` overrides `get_matching_job_ids`, `get_list` (which rechecks every fetched id) and `get_count`, and a replacement `remove_failed_jobs` keeps the System Manager check and deletes only this site's exact ids. Two of its round-1 review findings are open at `4b2f72d9` (3.3).
3.2 **(P)** An override is allowed only when **all** of these hold:
- it fixes a confirmed tenant-isolation or security defect in the pinned engine version;
- it uses a documented hook point, not an import-time replacement. The only exceptions are the replacements listed in 3.7 (amendment of 2026-12-09). Each of them still meets every other condition here;
- it covers every dispatch path that reaches the protected operation, so the upstream code is not reachable another way. For example, the RPC dispatcher applies `override_whitelisted_methods` (upstream `frappe/handler.py:67`), but the upload callbacks call a whitelisted method by name without it (`handler.py:163`, `:247`);
- it only narrows what the caller can see or do, never widens it, and keeps upstream permission checks;
- it does not reveal whether a foreign object exists. An id outside the site is refused before lookup, with the same visible response as a missing id. Same-site access and upstream authorisation stay as they are;
- it fails closed;
- it stays thin, with no business logic, per ADR-0080 point 2.
3.3 **(P)** Each override is tested as follows, and every test must pass at the reviewed head:
- a unit test that the hooks resolve to our code;
- for each protected operation, a written list of every reachable dispatch path and a test for each path;
- on the raw synthetic bench with the ERP-020 guard off (SEC-004 harness), in both directions:
  - own-site success as the positive control;
  - the prefix twin's data preserved (for cleanup, its failed jobs and registry membership);
  - for by-id paths, equal responses for a foreign id and a missing id;
- the same routes with the guard on, as a separate test;
- the SEC-004 live three-site suite (`.github/workflows/sec-004-live-isolation.yml`). It runs only on schedule or `workflow_dispatch`, so each override PR needs a dispatch on its own head.

Each override change is a tenancy change. This ADR is the ADR of record for an override that meets 3.2; RULES 42 still requires a security review of each override PR by a different model or founder, and Tier 3 review applies. For #575, run 47772079215 (`workflow_dispatch`, head `4b2f72d9`) passed; it counts for that head only. It does not cover two findings that #575's round-1 review left open at `4b2f72d9`, both from a static trace, not reproduced. On the raw bench, the upload callbacks reach the upstream cleanup. The by-id loader tells a foreign id from a missing one. #575 meets this section only once both are closed.
3.4 **(P)** Each override is checked again on every engine version bump, inside the upgrade procedure (`docs/architecture/engine-version-policy.md` section 5, step 5). An override is removed only when the 3.3 behavioural tests pass with the override absent, on the exact candidate image digest. An upstream tag or release note is not proof, because the packaged commit is UNVERIFIED (`engine-version-policy.md:16`). For a 3.7 import-time replacement, assigning to an upstream name that was renamed or no longer read fails open without an error. So the re-check must show, through the behavioural tests listed for that item, that the engine still reads the replaced name; finding that the assignment ran is not enough. The tests stay after removal. A rollback to an image that still has the defect turns the override back on before that image serves a tenant.
3.5 **(P)** Each confirmed upstream defect is reported upstream through the upstream project's security channel, because it is a cross-tenant leak. **Status: not filed as of #575 head `4b2f72d9`.** Filing it is an action for the founders (an external action), not a precondition for #575.
3.6 **(P)** An override protects only sites that have our app installed, and the leak is on the reading site's side: a site without our app runs the upstream filter. Every site that shares a bench's queues with a tenant site must have it, with the same fail-closed check; this covers ERP-003 tenant sites and any default, test or admin site on that bench. A site without it is not served from a tenant bench and is out of policy. From creation until a fail-closed check passes, a site is admitted neither to routing nor to the shared bench queues (no scheduled or enqueued job runs for it). The check confirms the app is installed and its hooks are in effect: the overrides required for the image digest the site runs (after a 3.4 retirement that set no longer has the retired one; after a rollback it has it again) and, always, the ERP-020 guard (`CE/hooks.py:53`) resolve to our code. It also refuses a site name containing `:` (2.3). A missing app or a hook not in effect keeps both routing and the queues closed. The check runs again after any change to a site's installed apps (for that site) or to the bench's app set (for every site on that bench), and before a site is re-admitted after a restore or an upgrade. A site that fails the re-check is closed as above until it passes. Regression tests cover a missing app and a hook not in effect. Owners:
- initial admission: PLAN PLT-003 ("Tenant provisioning service"). The fit is by scope: in ADR-0040 (Proposed), step 6 (`verify_site`) checks only the installed app list today, and step 10 (`register_route`) gates routing only. Adding the effective-hooks check, holding the queues closed until it passes and gating step 10 on it needs an ADR-0040 amendment;
- re-admission after a restore: PLAN DAT-004 ("Per-tenant backups and point-in-time restore", gate G3);
- re-admission after an upgrade: **owner: open (founder decision)**. ERP-004 wrote the upgrade procedure and is done;
- the check for sites on a tenant bench that are not tenant sites, and the re-check after a change to a site's installed apps or the bench's app set: **owner: open (founder decision)**.

Until PLT-003 adds the check, the dev provisioner accepts any `--apps` list (`scripts/provision_tenant_site.py:627`) and checks only the requested apps (`:556-560`). A site it makes without our app is out of policy on a tenant bench.

3.7 **The allowed list (amendment of 2026-12-09, partner decision D1).** These are the only replacements of engine behaviour SEC-021 makes. The list matches, one to one, what `CE/sec_021_rq_sinks.py` and the SEC-021 entries of `CE/hooks.py` install in PR #575 at round 10. Each item is subject to 3.2 (for part A, every condition except the hook-point one), 3.3 and 3.4, and is a tenancy change under RULES 42. The tests named below are the ones that exist today.

**Status of 3.3 for #575.** #575 meets 3.3 only when, at its final head, the real-bench CI job (the raw-bench tests both ways and the guard-on `test_11`) is green and a SEC-004 live run (`workflow_dispatch` of `.github/workflows/sec-004-live-isolation.yml`) passes on that same head. The record is that run, linked on the PR. This ADR names no run, so it does not change when the run passes. A run at an earlier head does not count for a later one: any later commit voids it. A local run is review evidence, not the 3.3 record.

A replacement not on this list is forbidden: adding, widening or moving one needs a further amendment with its own tests. Test names refer to these files:
- **offline:** `CE/tests/test_sec_004_live_helpers.py`. An **offline pin** in that file reads the source (its syntax tree) and does not run it. It fixes the shape of the code, and it is not behavioural proof under 3.4;
- **real bench:** class `TestSec021RqJobSiteScope` in `CE/tests/test_ce_sec_005_real_bench.py`;
- **live suite:** `CE/tests/live_sec_004_bench_attacks.py`;
- **guard on:** `CE/tests/test_ce_sec_005_live_http.py`.

**A. Import-time replacements, the exceptions to 3.2's hook-point condition.**

`install()` sets them when `CE/sec_021_rq_sinks.py` is imported. Round 10: every engine entry imports it at start-up, before it serves a request or takes a job.
- **Web:** the image entrypoint (`infra/dev/docker/entrypoint.sh`) exports `GUNICORN_CMD_ARGS=--config=python:change_engine.sec_021_rq_sinks` to every command it runs. The gunicorn master of each web entry (dev `start`, the headless `change_engine.wsgi`, the SEC-004 raw WSGI) loads that module as its configuration before it forks a worker. The module sets no gunicorn setting.
- **Worker:** the entrypoint's `worker` runs `bench worker` through `run_bench_command` in that module, so every job runs in a process forked from one that has installed.
- Without the module, neither entry starts.
- **Tests:** real bench `test_web_entries_install_the_sinks_before_any_request` and `test_worker_entry_installs_the_sinks_before_any_job` (fresh processes started as the running entry starts them); `infra/dev/docker/tests/test_engine_entrypoint.py` `test_every_command_gets_the_sinks_as_gunicorn_config` and `test_web_and_worker_do_not_start_without_the_sinks`.

`CE/rq_job_controller.py` still imports the module, through the `before_request` and `before_job` hooks (B4, B5) and the `override_doctype_class` load (B1, B2). For a process started another way, that is the only install (Known limit, below). The replacements exist because no documented hook reaches these sinks, and in round 7 every route to the upstream cleanup still ended in the same upstream code.

- **A1. `frappe.core.doctype.rq_job.rq_job.filter_current_site_jobs`** is rebound to the exact `<site>::` predicate (`site_job_ids`, 2.2).
  - **Why:** the upstream cleanup, its two re-exports in upstream test modules, and the upstream list all read this module global. Rebinding it scopes them under any name and from any route (RPC alias, upload callback, job, template, virtual field, Scheduled Job Type).
  - **Tests:**
    - offline pins `SinkTests.test_controller_import_installs_the_sinks` and `test_sinks_use_the_exact_predicate_and_refuse_by_type`;
    - real bench `test_upstream_cleanup_and_list_code_scope_exact_ids_by_every_name` and `test_virtual_field_options_cannot_run_a_cleanup_alias`;
    - live `test_virtual_field_options_spare_the_prefix_twins_failed_job`, both ways.
- **A2. `frappe.utils.background_jobs.truncate_failed_registry`**, the default failure callback of every job, is rebound so a failing job trims only its own site's failed-job registry.
  - **Why:** upstream trims every site's registry to one bench-wide limit, so one tenant's failures evict another tenant's failed jobs. Kept in #575 by decision D2.
  - **Jobs queued before the deploy:** they store the upstream dotted name, which RQ resolves in the job's own process when the job fails. In a worker started through the entrypoint, that process is forked from one that installed at start-up (round 10), so the name resolves to this version, also for a job that fails before the `before_job` hook (the round-8 security review's M1). A worker started another way is under the Known limit.
  - **Tests:** real bench `test_failure_callback_trims_only_the_failing_jobs_site` and `test_worker_entry_installs_the_sinks_before_any_job` (a fresh worker started with the entrypoint's command takes a job with the upstream name that fails before the hook).
- **A3. `frappe.utils.background_jobs.Callback`** is rebound to `FunctionCallback`, which refuses a callback given as a dotted name.
  - **Why:** a sandbox can pass `on_success` or `on_failure` by name through `frappe.enqueue`. The worker then imports that function and calls it with the raw Redis client. Upstream itself passes only functions.
  - **Tests:** real bench `test_job_callbacks_named_by_a_string_are_refused`.
- **A4. `frappe.utils.safe_exec._validate_attribute_read`** (a private upstream name) is wrapped to refuse every attribute read on an RQ `Job`, `Queue`, `BaseRegistry` or `Worker`, or on a `Redis` client. The refusal is by type.
  - **Why:** in RestrictedPython (`safe_eval` and `safe_exec`), `frappe.enqueue(...)` and `doc.queue_action(..., enqueue_after_commit=False)` return a job whose `connection` reaches every site's jobs.
  - **Tests:**
    - real bench `test_virtual_field_options_cannot_reach_the_redis_queue_client` and `test_notification_condition_cannot_reach_the_redis_queue_client`;
    - the live test under A1.
- **A5. `jinja2.sandbox.SandboxedEnvironment.is_safe_attribute`** is wrapped to refuse the same types.
  - **Scope:** this patches a third-party library class for the whole process, so it covers every Jinja sandbox in that process, not only the engine's.
  - **Why:** a template given a live document can reach a job the same way as in A4.
  - **Tests:** real bench `test_template_given_a_live_document_cannot_reach_the_redis_queue_client`.

**B. Documented hook points** (`CE/hooks.py`, code in `CE/rq_job_controller.py`). These meet 3.2 as written and are listed so that the list is complete.
- **B1. `override_doctype_class` "RQ Job" → `SiteScopedRQJob`.** It replaces `load_from_db` (a foreign id is refused before Redis is read, with the same answer as a missing id), `get_matching_job_ids`, `get_list` (which rechecks every fetched id) and `get_count`.
  - **Tests:**
    - offline `RqJobSiteScopeTests` (its predicate tests run the code; its hook, controller and refusal-shape tests are offline pins);
    - real bench `test_hooks_select_the_site_scoped_controller_and_cleanup`, `test_list_and_count_show_only_exact_site_ids_both_ways` and `test_single_read_is_exact`;
    - live `test_prefix_twin_list_and_count_on_every_route_both_ways` and the by-id route tables.
- **B2. `override_doctype_class` "Scheduled Job Type" → `HookOnlyScheduledJobType`.** It replaces `execute`, which now runs only a method registered in `scheduler_events` or a Server Script row.
  - **Tests:**
    - offline pin `SinkTests.test_scheduled_job_type_runs_only_hook_methods`;
    - real bench `test_scheduled_job_type_runs_only_hook_methods` and `test_forced_run_of_a_saved_upstream_row_spares_the_twins`.
- **B3. `override_whitelisted_methods`**, upstream `remove_failed_jobs` → our `remove_failed_jobs`. It keeps the System Manager check and deletes only this site's exact ids.
  - **Tests:** real bench `test_failed_job_cleanup_deletes_only_this_sites_jobs` and `test_hooks_select_the_site_scoped_controller_and_cleanup`.
- **B4. `before_request` `refuse_override_bypass`.** It refuses, with the route guard's plain 404, a request that would reach an overridden upstream function without its override (upload callbacks and re-exported aliases).
  - **Tests:**
    - offline `OverrideBypassTests` and offline pin `RqJobSiteScopeTests.test_bypass_refusal_is_the_plain_guard_response`;
    - real bench `test_override_bypass_refused_in_process` and `test_bypass_refusal_logs_each_value_cut_to_200_characters`.
- **B5. `before_job` `refuse_override_bypass_job`.** It refuses a job whose method, or whose `job_type` or `function` keyword argument, names an overridden upstream function.
  - **Tests:** offline `JobOverrideBypassTests`; real bench `test_jobs_naming_the_upstream_cleanup_are_refused_before_they_run`.
- **B6. `doc_events` "Scheduled Job Type" `validate` → `refuse_overridden_scheduled_job`.** It refuses to save a row whose method names an overridden upstream function.
  - **Tests:** offline pins `JobAndScheduledJobHookTests`; real bench `test_scheduled_job_type_naming_the_upstream_cleanup_is_refused_on_save`.
- **B7. `after_request` `end_unanswered_request` (round 10).** A request that has no response rolls back and closes its database session. That happens when building the response raises (a refused virtual-field read under A4, or any failing `options` expression) and upstream's error handler raises again: the request then leaves before `frappe.destroy` runs, and its read transaction would hold metadata locks, stalling DDL on the tables it read, until its thread's next request. It replaces no engine behaviour; upstream commits only when the handler succeeded, so nothing it would keep is rolled back. Unlike part A it is a hook, so it comes from the hooks cache: a stale cache drops it, and then DDL waits again (availability, not isolation). Upstream runs the after-request hooks in one `try`; the only other one on the pinned apps is `frappe.monitor.stop`, which catches its own errors. `response=None` also covers every HTTP-error answer, including each ERP-020 guard 404: each such request now costs one rollback round trip, and rollback watchers run where upstream would have closed a GET without them. There is no data risk.
  - **Tests:** guard-on `test_11` (no session left open after the refused read, and no transaction still holds Sales Order or Sales Order Item).

**Not on the list.** The other `CE/hooks.py` entries replace no engine behaviour:
- the ERP-020 route guard;
- the runtime-policy, Hijri and record-event `doc_events`;
- `scheduler_events`;
- the `jinja` print method;
- the install hooks.

The bench setting `disable_render_safe_exec: 0` (`infra/dev/docker/entrypoint.sh`) is configuration, not a replacement.

**Known limit.** Since round 10, web and worker processes started through the engine image's entrypoint install the A items at start-up. A process started any other way does not: a bench console, `bench execute`, `bench migrate`, `bench run-tests`, a plain `bench worker`, or a gunicorn whose command line passes its own `--config` (it replaces the entrypoint's). There, the A items take effect only once a request or job hook imports `CE/rq_job_controller.py`; before that, a sandbox evaluation, or a failing job that carries the upstream callback name, runs the upstream code. These are operator commands, not tenant requests or jobs; whether a tenant can reach one is UNVERIFIED. **Owner: partner, under SEC-021** (this ADR's plan row). **(P)** Close it by importing the module from an app `commands` module, which the pinned engine's bench command loader imports for every bench command (`frappe/utils/bench_helper.py` `get_app_commands`, read in the pinned image on 2026-12-09), or accept it in writing. Either is a further amendment.

### 4. Next SEC-021 slice (not in this ADR's PR, not in #575)
- **RQ Worker doctype.** Upstream `frappe/core/doctype/rq_worker/rq_worker.py:90` checks `current_job.startswith(frappe.local.site)` with no `::`, so a site's worker list shows a prefix twin's current job id. Workers are shared by the bench and no tenant owns them. Every tenant's System Manager sees bench-wide worker data on three paths. By id (`load_from_db`, `rq_worker.py:39-46`) and list (`get_list`, `:49-62`, only workers with a PID) return per-worker details (`serialize_worker`, `:83`): name, queues, state, PID, heartbeat, job counts and working time. Count (`get_count`, `:65-66`) returns the bench-wide number of workers. The slice covers all three, testing the per-worker fields on by id and list and the aggregate on count. An exact `<site>::` prefix can scope only a worker's current job; the shared worker data is withheld from tenants, not scoped. It follows 3.2 and 3.3. The ERP-020 route guard blocks the route today and stays required.
- **Failed-job registry cap.** Upstream `frappe/utils/background_jobs.py:616` `truncate_failed_registry` trims each queue's failed registry bench-wide, so one tenant's failures can evict another tenant's failed jobs. This is an availability and forensics issue, not a prefix bug. **Amended 2026-12-09 (D2):** fixed in #575 instead (3.7 item A2), so it is no longer part of this slice.
- Still open under SEC-021 after #575: PLT-024 gateway blocking, PLT-003 hostname validation, and the combined three-site live run with the ERP-020 guard on.

## Alternatives rejected
- **Lower-case or normalise ids on input:** this silently remaps one tenant onto another's spelling (Q-311 rejects silent remapping), and it hides caller bugs.
- **Adopt the contract's looser pattern:** a 65-character id gives a host label over 63 octets, a trailing `_` gives a trailing `-`, and `t___x` gives `t---x`, which puts `--` at positions 3 and 4. None of these is a valid or safe label.
- **Change the contracts now:** that is Eldon's lane and needs a contract version. The runtime backend and the endpoints refuse any id outside 1.1 meanwhile (1.3, 1.4).
- **Drop the emitter's engine-marker check to get one rule:** that weakens an ADR-0016 control. Provisioning refuses such ids instead (1.5).
- **Rely on a site-naming rule or hostname canonicalisation alone:** custom domains recreate prefix twins (R-032).
- **Patch or fork the engine:** every upgrade would have to carry the patch forward. Documented hooks reach the defect without that, provided every dispatch path is covered (3.2).
- **Wait for an upstream fix:** the leak is live, and the fix date is unknown.
- **Only block the routes at the gateway (PLT-024):** a single control, and in-process callers still reach the controller.

## Consequences
- One tenant id grammar for the engine app and provisioning; the audit store follows in a follow-up (1.5). The emitter keeps its `platform` and engine-marker refusals, and provisioning allocates no id it would refuse (1.5). Provisioning and the emitter's pattern converge in ERP-039, and the contracts in Eldon's next version. Today the provisioning and strict grammars are disjoint (no id passes both). So ERP-039 renames the dev and live-suite tenant ids, keeping an explicit prefix twin, and must land before the app is installed on any tenant (PLAN ERP-039).
- Every override PR carries per-path tests and Tier 3 review (3.3). Every engine version bump gains an override re-check, and an override is removed only on override-absent evidence (3.4).
- A site that shares a bench's queues with a tenant site is admitted to routing and the shared queues only with the app and the hooks required for its digest in effect, and is re-checked after any change to its installed apps or the bench's app set (3.6; PLT-003 at creation, DAT-004 after a restore).
- No site name on a bench contains `:` (2.3).
- Open for founder decision: owners for binding enforcement on the queue paths, for the tenant-serving condition before the binding is active and for refusing `:` in `site_map` and custom-domain mapping (2.3); for re-admission after an upgrade, for the check on non-tenant sites and for the re-check after app changes (3.6); and for the audit store follow-up row (1.5).
- #575's open items stay under SEC-021: R-032 text update, RQ Worker, PLT-024, PLT-003, and the guard-on three-site run. The failed-registry cap moved into #575 (D2, 2026-12-09). Its two round-1 findings are its own to close (3.3).
- Five import-time replacements (3.7 part A) are allowed by name. Each engine version bump must show they still take effect (3.4).
- **Ordering (founder decision):** this ADR goes in its own PR, "#575 merges after it", and ERP-039 follows #575.

## Links
- ADR-0006 (site per tenant), ADR-0016 (invisible engine), ADR-0035 (review tiers), ADR-0040 item 5 and steps 6 and 10 (provisioning identifiers and checks), ADR-0069 item 3.1 (hostname validation), ADR-0073 assumption B1 and items 1.4 and 1.6 (Q-311, site binding), ADR-0080 point 2 (thin engine apps), ADR-0083 (in-process app licence).
- Q-311 (`docs/open-questions.md:274`; answer in open PR #374). R-017 and R-032 (`docs/risks.md`). PLAN rows SEC-021, ERP-039, PLT-003, PLT-024, CE-SEC-017, DAT-004, ERP-004. Engine upgrade procedure: `docs/architecture/engine-version-policy.md` section 5.
- PR #575 (open; head `4b2f72d9`). Upstream sources at `v15.126.0`: <https://github.com/frappe/frappe/blob/v15.126.0/frappe/core/doctype/rq_job/rq_job.py>, <https://github.com/frappe/frappe/blob/v15.126.0/frappe/core/doctype/rq_worker/rq_worker.py>, <https://github.com/frappe/frappe/blob/v15.126.0/frappe/utils/background_jobs.py>, <https://github.com/frappe/frappe/blob/v15.126.0/frappe/handler.py> (accessed 2026-12-07).

## Supersedes
None. Edits none of ADR-0006, ADR-0040, ADR-0069 or ADR-0073.
