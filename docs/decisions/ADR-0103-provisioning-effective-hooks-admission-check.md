# ADR-0103: Provisioning admits a site to routing and the shared queues only after an effective-hooks check

Status: Proposed
Owner: partner
Approved by: pending (security review by a different model, then both founders line by line; Tier 3 under ADR-0035 item 1 and RULES 42, because it touches tenancy)

Plan ID: PLT-003. Internal document: it names the engine (ADR-0016). `CE/` means `apps/engine/change_engine/change_engine/`. Repo line numbers are at main `97e545e5`. Items marked **(P)** are choices this ADR proposes beyond ADR-0099 3.6. Everything else restates ADR-0099 3.6 or ADR-0040.

## Context
- ADR-0099 3.6 (Proposed) says an app-level override protects only a site that has our app with its hooks in effect, because the leak is on the reading site's side. From creation until a fail-closed check passes, a site is admitted neither to routing nor to the shared bench queues. It gives initial admission to PLT-003, and says that ADR-0040 needs an amendment for it.
- ADR-0040 (Proposed) item 3, step 6 `verify_site` checks only `health`, `capabilities` and the installed app list (line 24). Item 3, step 10 `register_route` gates routing only (line 28). An app on the list can still have a hook that is not in effect. PR #579's review (finding M4) raised this.
- On 2026-12-07 the partner accepted the recommendation of "a short ADR superseding ADR-0040 on PLT-003's row" (partner's words: "Continue with your recommendations"). It is recorded in the session log in open PR #577, not yet on main.
- Today the dev provisioner accepts any `--apps` list (`scripts/provision_tenant_site.py:627`) and checks only the requested apps (`:556-560`). On main the only required hook is the ERP-020 guard (`CE/hooks.py:53`). Open PR #575 (head `e4c1965f`) adds the RQ Job overrides and a second `before_request` guard, `change_engine.rq_job_controller.refuse_override_bypass`, which the overrides need (its `CE/hooks.py:55-65`).
- Evidence from the upstream engine at tag `v15.126.0`, the pinned version (`docs/architecture/engine-version-policy.md:16`; the packaged commit is UNVERIFIED), read on 2026-12-07 at https://github.com/frappe/frappe/tree/v15.126.0:
  - `override_doctype_class` and `override_whitelisted_methods` use only the last registered entry (`frappe/model/document.py:106-108`, `frappe/__init__.py:2548-2551`). An app installed later can shadow ours while ours stays in the list.
  - Outside developer mode `get_hooks` serves a cached map (`frappe/__init__.py:1634`).
  - `enqueue` and `execute_job` (`frappe/utils/background_jobs.py:59`, `:193`) check no scheduler setting. Turning a site's scheduler off stops its scheduled ticks, not jobs enqueued for it.

## Decision
1. **Step 6 gains an effective-hooks check.** It runs after the checks step 6 already makes, and only reads. It passes only when all of these hold:
   - **(P)** it runs in the target site's own context: the engine's current site (`frappe.local.site`) equals the exact target name, never a default or fallback site. That name contains no `:` (ADR-0099 2.3);
   - our app is installed on the site;
   - **(P)** every serving unit of the bench reports one immutable `@sha256:` image digest and one commit for each local app, and both equal the bench's expected pair (Decision 2), extending the image pin rule (`engine-version-policy.md:29`) to running code. Units agreeing on any other pair fail:
     - the units are those the platform's deployment record lists for the bench (each web, adapter and shared-worker container, and any other container that runs engine or app code in a site's context; whether the scheduler process runs the overridden code is UNVERIFIED), never those that report. A listed unit that does not report, or an unknown or empty list, fails;
     - a local app is one that tracks repo HEAD (`change_engine` today, `engine-version-policy.md:29`). The rule applies whether or not the image bakes the app in, so it does not depend on the production layout (D18);
     - the commit must identify the code the unit's processes run for the site: for a long-lived process, the code it loaded, not what is on disk now. A unit that cannot show this (no commit stamp, uncommitted changes, a process not restarted after an update) reports none. A missing, unpinned or mismatched digest or commit fails. The check's own process is held to the same rule;
   - every hook in that pair's required set (Decision 2) resolves to its expected target, as below.

   **(P)** Resolution is the engine's own, in the site's context, on the running image. The v15.126.0 lines in Context are evidence of that behaviour, not the rule:
   - for a hook where one entry wins (`override_doctype_class`, `override_whitelisted_methods`), the winning entry is the expected target. Being in the list does not pass;
   - for a chain hook (`before_request`), every expected target is in the resolved chain;
   - every expected target imports to the expected class or callable in that runtime. A matching name alone does not pass;
   - the cached hook map that requests and jobs use and a fresh load from the installed apps give the same result.

   The app list alone never passes the check.
2. **Required set and trust boundary.** **(P)** The platform records, in reviewed configuration outside the engine image and the site, one expected pair per tenant bench: an image digest and the commit of each local app. For each pair it holds a required set that names every hook with its kind and exact expected target. The set covers every override that ADR-0099 3.6 requires for that pair (the set changes with a 3.4 retirement or a rollback), every `before_request` guard those overrides need (`refuse_override_bypass` at #575 head `e4c1965f`) and, always, the ERP-020 guard. Only a reviewed change moves the expected pair or writes a set: an override PR under ADR-0099 3.3, the 3.4 upgrade and rollback procedure, or a reviewed deploy of a new app commit, which writes the new pair's set with its content carried over unchanged. Our app tracks repo HEAD (`engine-version-policy.md:29`), so #575 merging gives a new pair as well as a new set. A pair that is no longer expected fails, so a bench whose units all run a superseded commit fails. The site's runtime reports only what it observes; provisioning compares and decides. Nothing the site or the engine reports defines what is required. An unknown pair or set fails the check.
3. **Fail closed.** **(P)** Wherever the check runs (step 6 or step 10), a negative result blocks that step at once, as a validation failure under ADR-0040 item 6. That covers any condition in Decision 1 failing. An error, or a check that cannot run, follows item 6's retry-then-block rule. In neither case is the step `done`. Resume always re-runs the check (ADR-0040 item 22), so resuming cannot admit a failing site. Who may resume is open point D16 (Consequences).
4. **Shared queues closed from creation.** Step 3 `create_site` creates the site closed to the shared bench queues. Closed means no job for the site runs on a shared worker, scheduled or enqueued. Turning the site's scheduler off is not enough on its own (Context). A job enqueued for the site while it is closed never runs before a pass.
   - **(P)** The queues stay closed until step 10 opens them after its check and the invisibility probe pass (Decision 5); the step 6 check does not open them. Step 6 stays read-only (`docs/architecture/tenant-provisioning.md:34`), and routing and the queues share one admission point.
   - This assumes steps 3 to 9 need no job to run for the site. Our app enqueues none outside its tests. Its only deferred work is the `publish_pending` scheduler event (`CE/hooks.py:79`), so outbox rows from the initial apply wait until the queues open. Whether the engine itself needs a job during steps 3 to 9 is UNVERIFIED. If it does, this ADR is revised before production.
   - **(P)** If the pinned engine cannot create a site closed (UNVERIFIED), PLT-003 refuses the site's jobs on the worker side. If PLT-003 can do neither, provisioning blocks before production, as ADR-0040 item 21 does for hardening.
5. **Step 10 runs closed, then checks, then admits.** **(P)**
   - **Order.** Each run of step 10 starts closed: it closes the queues and removes any route an earlier attempt left. It then re-runs the check in its own observe (ADR-0040 item 4), because step 7 can park for a long approval wait. Only after a pass does it register the internal or disabled route and run the invisibility probe. Only after the probe passes does it open the queues, and then bind the public host. Step 10's other gates stay as ADR-0040 states them.
   - **Post-condition.** Step 10's post-condition includes a check that passed in that run, so item 4's observe cannot record `done` from an existing route or an earlier pass. A resumed pass re-opens the queues this way.
   - **Invariant.** Every exit from step 10 other than `done` removes every route (the probe route included) and closes the queues. This covers a negative result, an error before each retry, a failed probe and a block. If a removal or close fails, the step blocks with an alert, never records `done`, and the next run or cancel retries the close first.
6. **Cancel.** **(P)** This ADR adds two things to ADR-0040 item 6's cancel-before-`register_route` rule: the cancel closes the queues before any other step of that rule, and it removes every route step 10 registered, the public host included (a crash can leave it bound). The rest of that rule stands unchanged: the atomic legal-hold check, deleting the empty site and database, scheduling the created secrets for destruction with the slug tombstone, and marking `cancelled`.
7. **Tests.** PLT-003 adds regression tests. In each case the step is `blocked`, no route is registered and no job runs for the site:
   - a missing app, or a required hook not in effect;
   - a one-winner override shadowed by a later app's entry;
   - a missing `before_request` guard: the ERP-020 guard, and `refuse_override_bypass` once #575 merges;
   - an expected target that does not import;
   - a site name with `:`, or a check that runs in another site's context;
   - an unknown pair or set; a missing or mismatched digest or app commit in a listed unit, including a process not restarted after an app update and all units agreeing on a superseded pair; a listed unit that does not report;
   - a check error (retries, then blocks);
   - a resume while the site still fails (the check re-runs and the step stays `blocked`);
   - a step 10 failure after step 6 passed (routes removed, probe route included; queues closed);
   - an enqueued job and a scheduled job for a closed site (neither runs);
   - a cancel with the queues open (they are closed before the site is deleted).

   A positive control shows a correct site passing, with no job for it running before step 10 passes.
8. **Not decided here.**
   - **How the check reaches the site** is left to the PLT-003 implementation, within these limits **(P)**:
     - it only reads, and holds neither `S06` nor `S08` (ADR-0040 item 13; ADR-0038 items 13 and 18);
     - it is not the step 3 `provisioning-site-init` job, which has create-time write custody.
     - A process in the site's context loads that site's config (`S05`, `S21`), as every worker in the pool already does (ADR-0038 Consequences, residual risk 1).
     - `capabilities()` is build-wide and takes no input (`contracts/engine-adapter/capabilities.schema.json:6`, `:11`), so it cannot carry a per-site answer. A new per-site adapter operation is a contract change, in Eldon's lane, and needs its own ADR.
   - **How a unit shows the commit its processes run** is left to PLT-003. Whether it can on the pinned engine is UNVERIFIED: at v15.126.0 `start_worker` pre-imports no app module and a job's method is imported only when the job runs (`frappe/utils/background_jobs.py:287-327`, `:208`); whether each job runs in a newly forked process, and what the worker-pool path (`:330-376`) loads, are UNVERIFIED. If PLT-003 cannot show it, provisioning blocks before production, as in Decision 4.
   - **Where the bench's expected pair, the required sets, the list of serving units and their reports are recorded, who owns that record, and who reviews a move of the pair** (proposed: the pin change authority, `engine-version-policy.md:32`). Decision 2 fixes only which changes may write the pair and the sets.
   - **The queue-closing mechanism**, within Decision 4.
   - **Re-admission after a restore** belongs to DAT-004 (ADR-0099 3.6).
   - **ERP-048.** It is not on main. In open PR #577 (`docs/PLAN.md`, ERP-048 row) it owns:
     - the check for non-tenant sites on a tenant bench;
     - the re-check after a change to a site's installed apps or to the bench's app set;
     - re-admission after any engine or app upgrade (partner decision 2026-12-07).

     For both re-checks the row closes the affected sites to routing and queues from before the change until the check passes. **(P)** Its check and re-check are this ADR's check, Decision 1's digest and commit rule included. ADR-0099 3.6 on main lists these owners as open until #577 merges. This ADR changes neither ADR-0099 nor ERP-048's row.
   - **No hook check joins the drift fingerprint** (ADR-0040 item 21).

## Alternatives rejected
- **Keep step 6 as an app-list check.** A listed app with a hook not in effect still runs the upstream filter (ADR-0099 3.6).
- **Count list membership as "in effect".** A later app's entry wins for a one-winner hook (Context).
- **Close the queues by turning the scheduler off.** That does not stop enqueued jobs (Context).
- **Open the queues at step 6.** Step 6 would no longer only read. The queues would stay open through step 7's approval wait, and every later failure, crash and cancel would have to close them again.
- **Check only before routing.** The site's jobs would run in the shared queues from creation, which ADR-0099 3.6 forbids.
- **Trust step 6's record at step 10.** Hooks can change during an approval wait, and step 10 is the last point before a tenant is reachable.
- **Let the site or the engine report its required set.** A site with a hook missing would then define its own requirement.
- **Rely on the image digest alone, or read the app commit from disk at check time.** Our app tracks repo HEAD and is bind-mounted in dev (`engine-version-policy.md:29`, `infra/dev/docker/docker-compose.dev.yml:81`), so a process not restarted after an update can run an older version of a required symbol that the check's own process never sees.
- **Edit ADR-0040 in place.** The partner accepted a superseding ADR (Context). A superseding ADR also leaves ADR-0040's review record as it is.

## Consequences
- PLT-003's code builds the check. That PR also updates `docs/architecture/tenant-provisioning.md`, which this ADR does not edit:
  - rows 3, 6 and 10 of the step table (`:31`, `:34`, `:38`);
  - section 4, the failure matrix and its cancel row (`:55-73`);
  - PROV-008 (`:102`);
  - the test list.
- Steps 7 to 9 run with the queues closed, so events from the initial apply are published only after step 10 (Decision 4).
- The digest and commit rule is a snapshot at each check. On a mutable app directory, a process that starts later, or code a process imports later, loads what is on disk then. ERP-048 owns later changes (it closes the affected sites before the change until the check passes); D18's recommendation would remove the gap.
- **(P)** This ADR is not Accepted before ADR-0099. ADR-0040 is not Accepted without it.
- Sites made by the dev provisioner stay out of policy on a tenant bench until PLT-003 lands (ADR-0099 3.6).
- **Open point D16 (founder decision, not decided here).** Does a negative effective-hooks result, at step 6 or step 10, count as a security signal under ADR-0040 item 22, so that a resume needs two people and a written reason? Errors that exhaust their retries would stay ordinary retry-then-block blocks.
  - **Recommendation: yes.** A negative result on a new site points to a bench or pipeline defect (wrong digest, shadowed hook, failed install) that can reach other sites on the bench. That is the same class as item 22's hardening and invisibility failures.
  - Note for the decision: a digest or app-commit mismatch during an ordinary rollout is also a negative result (Decision 3), so under this recommendation it too would need a two-person resume.
  - Until the founders decide, item 22 stays as written.
- **Open point D18 (founder decision, not decided here).** On a tenant bench, is an immutable app required (every local app baked into the image, every serving process replaced on each deploy, no bind mount or in-place update), or only preferred? Decision 1's commit rule applies either way.
  - **Recommendation: required.** The digest then pins our app too, the commit rule becomes a cross-check, the snapshot gap above closes, and a unit can show its commit with a build-time stamp. Dev benches keep the bind mount, with synthetic data only.
  - Until the founders decide, it is preferred. The production layout is UNVERIFIED.
- **Other open points:**
  - where the expected pair, the required sets, the unit list and the reports are recorded, and who reviews a move of the pair (Decision 8);
  - whether each unit can show the commit its processes run (Decision 8, UNVERIFIED);
  - whether the engine needs a job during steps 3 to 9 (Decision 4, UNVERIFIED);
  - whether the engine can create a site closed to the queues (Decision 4, UNVERIFIED).

## Links
ADR-0016, ADR-0035 item 1, ADR-0038 items 13 and 18 and residual risk 1, ADR-0040 items 3, 4, 6, 13, 21 and 22, ADR-0099 2.3, 3.3, 3.4 and 3.6. PLAN rows PLT-003, DAT-004 and ERP-048 (open PR #577). PRs #575, #577 and #579. R-032 (`docs/risks.md`). `docs/architecture/engine-version-policy.md`, `infra/dev/docker/docker-compose.dev.yml`. Upstream engine source at https://github.com/frappe/frappe/tree/v15.126.0 (accessed 2026-12-07).

## Supersedes
In ADR-0040, the following parts. The rest of ADR-0040 stands, including item 6's retry and block rules.
- Item 3, step 3 `create_site`: Decision 4 creates the site closed to the shared queues.
- Item 3, step 6 `verify_site`: Decisions 1 to 3 add the check and its failure handling.
- Item 3, step 10 `register_route`: Decisions 3 and 5 add the check, the queue opening and the teardown invariant.
- Item 6, the cancel-before-`register_route` rule, only as Decision 6 extends it: the queues close first and the public host is removed too. The rest of that rule stands, the atomic legal-hold check included.
