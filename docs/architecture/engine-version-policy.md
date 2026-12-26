# Engine version pin and upgrade policy

Status: draft
Owner: partner
Plan ID: ERP-004

This document defines how the platform pins its ERP engine stack (Frappe, ERPNext, HRMS, database, cache, base image) and promotes a newer version set safely. Every tenant runs on one shared pinned set behind the [engine adapter](engine-adapter.md) ([ADR-0002](../decisions/ADR-0002-seed-engine-frappe-erpnext.md), [ADR-0008](../decisions/ADR-0008-no-client-specific-code.md)).

## 1. Current pinned set

The pins live in [engine-pins.json](../../infra/dev/docker/engine-pins.json) (ERP-040). Values below are copied from it and kept equal by `scripts/tests/test_erp_040_pin_copies.py`; the same copies sit in [apps/engine/README.md](../../apps/engine/README.md), [licence-register.md](../legal/licence-register.md) and [NOTICE.md](../../NOTICE.md). Last refreshed by `INF-006` (2026-12-17):

| Component | Exact pin in repo | Licence | Verification status |
|---|---|---|---|
| Engine base OCI image | `frappe/erpnext@sha256:b0f7ac10e470aa2450c8e6272773be5b35902d969f2bb6a8d9452f04c7d32883` | Mixed (MIT + GPL v3.0) | Headless live smoke test passed on the image built from it after the `INF-006` refresh ([log](../log/2026-12-17-partner-claude-code-inf-006-image-refresh.md)); the architecture it ran on is not recorded there, so every architecture is `UNVERIFIED` |
| Frappe Framework | `15.131.0` (`v15.131.0`, commit `60bcacf2d515f87b31365c9c236740c1d9d938bb`) | MIT | Source tree in the image matches the tag's tree, computed as `verify_dev_bench.py` does (`INF-006` log, 2026-12-17) |
| ERPNext | `15.129.2` (`v15.129.2`, commit `733286eba02fb866efff3165cac9ebc001bb9a90`) | GNU GPL v3.0 | Source tree in the image matches the tag's tree, computed as `verify_dev_bench.py` does (`INF-006` log, 2026-12-17) |
| Frappe HRMS | `v15.64.8` (`15.64.8`), `HRMS_COMMIT=186900a6e3db4e6f927f1ee20df745bbb082638a` | GNU GPL v3.0 | Commit verified at build and runtime |
| Change engine | `0.1.0` (`apps/engine/change_engine/`, adapted from `f0ce226dd8d050fbc947caf50657e651e01792b8`) | Proprietary / Founder contribution | Mounted read-write; version verified on synthetic site |
| MariaDB | `mariadb:11.4@sha256:f6eca93803e34766e787a96bad9e2ac5abbcdcb8e7f390a6f34e9bf3eee525e6` | GNU GPL v2.0 | Verified on synthetic bench (`11.4.13-MariaDB-ubu2404`); `verify_dev_bench.py`, bench tests, and `ERP-021` Phase 0 suite all passed on `2026-11-17`. `bench new-site` emits non-blocking `not yet tested with Frappe Framework` warning (`setup_db.py`) |
| Redis (`redis-cache`, `redis-queue`) | `redis:7.2.7-alpine@sha256:ddd16a9b1575a774c7e62956be8daa1de5b32cfb5c25b7a216aefed8e0919f9b` | BSD-3-Clause source; counsel review pending (`Q-15`) | `PING` verified; container contents/licence reading `UNVERIFIED` |
| Python and Node runtimes | `3.11.18` and `22.24.0` (what the base image ships; recorded in `engine-pins.json`, not chosen) | PSF / MIT | Checked by `verify_dev_bench.py` against the manifest |
| ERPGulf ZATCA | `Planned` (`CMP-002`) | MIT | Not yet pinned or built |

Additional `UNVERIFIED` bench state: on `2026-11-17` (`ERP-024`), an isolated bench booted cleanly on `mariadb:11.4@sha256:f6eca93803e34766e787a96bad9e2ac5abbcdcb8e7f390a6f34e9bf3eee525e6` (`11.4.13-MariaDB-ubu2404`), provisioned two synthetic `.localhost` sites via `bench new-site`, and passed `verify_dev_bench.py`, the `infra/dev/docker/tests` suite (16 passed, 1 networked build test skipped), and the `ERP-021` Phase 0 suite (`E0-1`..`E0-6` `"all_passed": true`). Running real-tenant production workloads and `bench build --no-cache` from scratch against remote registries on every commit remain `UNVERIFIED`.

## 2. Pin rules

- **Immutability:** Every OCI base and service image must resolve by `@sha256:` digest (human-readable tag retained alongside for clarity). Every upstream app cloned outside the base image must pin a release tag and verify its exact 40-character commit SHA at build time (`HRMS_COMMIT`). Local apps (`change_engine` and future `core`, `compliance`, `components`) track repo HEAD and declare `__version__`.
- **Single source of truth:** **Done (`Q-26`, `ERP-040`):** [engine-pins.json](../../infra/dev/docker/engine-pins.json) is the one machine-readable manifest read by the Docker build, Compose, and `verify_dev_bench.py`. The base image reaches the Dockerfile as the build argument `ENGINE_BASE_IMAGE`, which has no default. Still copied by hand: `.github/workflows/tests.yml` (MariaDB image, a test compares it), `contracts/engine-rigid-fields.json`, and component manifests. The rigid-field list (`contracts/engine-rigid-fields.json`) was read from the older tags `v15.124.5` (ERPNext) and `v15.126.0` (Frappe), not from the pinned set; it must be re-read at the next rigid-list refresh. The doc copies above are held equal by `scripts/tests/test_erp_040_pin_copies.py` (the table rows for the base image, Frappe, ERPNext, HRMS, change engine, MariaDB, Redis, and Python and Node).
- **Automated build and verifier checks:** [test_dev_bench_pins.py](../../infra/dev/docker/tests/test_dev_bench_pins.py) enforces `@sha256:` resolution for `engine`, `mariadb`, `redis-cache`, and `redis-queue`. [test_hrms_build_pin.py](../../infra/dev/docker/tests/test_hrms_build_pin.py) verifies build failure on commit mismatch. [verify_dev_bench.py](../../infra/dev/docker/verify_dev_bench.py) checks live app versions, HRMS commit, MariaDB `11.4.` series via `SELECT VERSION()`, Redis `PONG`, and, since `ERP-040`, the Python and Node versions and the `frappe` and `erpnext` source trees against the manifest.
- **Change authority:** Pins live in `partner`-owned `infra/` and `apps/engine/` paths ([ADR-0020](../decisions/ADR-0020-lane-guard.md)). Any pin change requires a PR reviewed by the other founder or a different model; changes touching auth, tenancy, contracts, or compliance require security review ([RULES](../RULES.md) rule 42).

## 3. Upstream facts with sources

All external facts below were checked on `2026-11-14`, unless a bullet gives its own date:

- **Frappe and ERPNext lifecycle:** Frappe supports two major versions at a time (~2.5–3 years each). `version-14` reached EOL on `2026-01-31`; `version-15` has planned EOL `End of 2027`; `version-16` has planned EOL `End of 2029`; `develop` is unsupported bleeding edge. Fixes are not auto-merged between branches and require separate backport PRs ([Supported-Versions.md](https://raw.githubusercontent.com/wiki/frappe/erpnext/Supported-Versions.md), accessed `2026-11-14`). Active `v16` releases exist (e.g., `v16.56.0` on `2026-11-10`; [Frappe releases](https://api.github.com/repos/frappe/frappe/releases?per_page=10), accessed `2026-11-14`). A fixed calendar patch cadence (weekly vs monthly) is `UNVERIFIED` in official release docs, though patches ship frequently via automated GitHub releases (`v15.126.1` on `2026-11-10`).
- **Python and runtime dependencies:** Frappe `version-15` requires `requires-python = ">=3.10,<3.15"` (the pinned tag `v15.131.0` says `>=3.11,<3.15`, pyproject line 7, accessed `2026-12-18`) and the Python Redis client `redis~=4.5.5` (a client library pin, not a server version) ([Frappe v15 pyproject](https://raw.githubusercontent.com/frappe/frappe/version-15/pyproject.toml), accessed `2026-11-14`), and ERPNext `version-15` requires `frappe >=15.111.0,<16.0.0` ([ERPNext v15 pyproject](https://raw.githubusercontent.com/frappe/erpnext/version-15/pyproject.toml), accessed `2026-11-14`). Frappe `version-16` requires `requires-python = ">=3.14,<3.15"` ([Frappe v16 pyproject](https://raw.githubusercontent.com/frappe/frappe/version-16/pyproject.toml), accessed `2026-11-14`).
- **HRMS compatibility:** Frappe HR declares `required_apps = ["frappe/erpnext"]` ([HRMS v15 hooks](https://raw.githubusercontent.com/frappe/hrms/version-15/hrms/hooks.py), accessed `2026-11-14`) and must match Frappe and ERPNext's major branch; mismatched major branches halt migration ([HRMS branching wiki](https://raw.githubusercontent.com/wiki/frappe/hrms/Changes-to-branching-and-versioning.md), accessed `2026-11-14`). Exact intra-`v15` patch bounds between ERPNext and HRMS are `UNVERIFIED` except by testing the combined set together.
- **MariaDB support and `10.6` EOL:** **MariaDB Community Server `10.6` reached EOL on `2026-07-06`**. `10.6.28` (`2026-08-13`) was its final community release; there will be no `10.6.29` and no further community bug or security fixes. Maintained Community LTS branches are `10.11`, `11.4`, `11.8`, and `12.3`; MariaDB Foundation recommends moving `10.6` directly to `11.8` or `12.3` ([MariaDB Q3 2026 release and 10.6 EOL](https://mariadb.org/mariadb-server-12-3-11-8-11-4-and-10-11-q3-2026-maintenance-releases-and-goodbye-10-6/), accessed `2026-11-14`). Community LTS policy provides 3 years of binaries after GA plus 2 years source-only critical/security fixes, or 5 years of binaries up to `11.4` ([MariaDB maintenance policy](https://mariadb.org/about/#maintenance-policy), accessed `2026-11-14`). Exact EOL dates are not confirmed from the Foundation. Third-party trackers list them as follows, all `UNVERIFIED`:
  - `10.11`: `2028-02-16`.
  - `11.8`: `2028-06-04`.
  - `11.4`: `2029-05-29`.

  Sources: [endoflife.ai](https://endoflife.ai/article-mariadb-eol.html) and [isitpatched.com](https://isitpatched.com/eol/mariadb), both accessed `2026-11-14`. If those dates hold, `11.8` outlasts `10.11` by only about four months, and `11.4` lasts longest.
- **What the pinned engine supports:** Frappe `15.131.0`'s own install check has three bands (unchanged from `15.126.0`):
  - Below `10.6`: warns "not supported".
  - `10.9` and later: warns "not yet tested with Frappe Framework".

  Source: [`frappe/database/mariadb/setup_db.py` at `v15.131.0`](https://raw.githubusercontent.com/frappe/frappe/v15.131.0/frappe/database/mariadb/setup_db.py), lines 102 to 111, accessed `2026-12-18`; the file is byte-identical to `v15.126.0`, where it was first read from the bench on `2026-11-14`. Not re-read from the running image.
  - `10.6` to `10.8` is the only band the engine calls tested. `10.7` and `10.8` were short-term releases that are long out of support.
  - Frappe's `bench` boilerplate CI also uses `mariadb:10.6` (`frappe/utils/boilerplate.py`).
  - So every maintained MariaDB branch (`10.11`, `11.4`, `11.8`, `12.3`) is one the pinned engine labels untested. Community reports that `10.11` runs `v15` without problems are anecdotal (UNVERIFIED: [discuss.frappe.io thread](https://discuss.frappe.io/t/mariadb-version-compatibility-issue-with-erpnext-15-on-ubuntu-24-04-lts/143511), accessed `2026-11-14`).
  - Q-25 is therefore a trade-off between a database without security fixes and one the engine has not tested. It is not a free upgrade. Plan row `ERP-024` tested `mariadb:11.4` (`11.4.13-MariaDB-ubu2404`) on the bench on `2026-11-17` with all verifier checks and `ERP-021` Phase 0 proofs passing.
- **Redis support:** `7.2.x` has extended security support until `7.4` end of support, alongside `7.4.x` and `8.2.x`–`8.10.x`. Redis permits `7.2` users to apply security patches from `7.4+` under `BSD-3-Clause` ([Redis SECURITY.md](https://raw.githubusercontent.com/redis/redis/unstable/SECURITY.md), accessed `2026-11-14`). Exact calendar EOL date for `7.2` and Frappe `v15` minimum Redis server version remain `UNVERIFIED`.

## 4. Upgrade classes

| Class | Trigger | Who approves | Required evidence | Rollback path |
|---|---|---|---|---|
| **Patch within `v15`** (`v15.x.y -> v15.x.z`) | Upstream bug fixes, non-breaking dependency fixes, platform stability need | `partner` + PR review (other founder or cross-model) | Clean build, pin tests, `verify_dev_bench.py`, conformance + `ERP-014` + `CMP-008` + canary | Re-pin prior digest; snapshot restore or forward-fix per `ADR-0028` |
| **Minor / feature within `v15`** (schema or behaviour shift, or adopting ERPGulf ZATCA) | Required platform capability or dependency alignment | Both founders (`RULES 42` if contract/compliance shifts) | All Patch evidence + synthetic `bench migrate` + ZATCA sandbox (`CMP-004`) + Arabic/RTL PDF check | Pre-upgrade per-tenant DB + files restore |
| **Major (`v15 -> v16`)** | `v15` approaching EOL (`End of 2027`) or required runtime/Python upgrade | Both founders + formal ADR | Dedicated spike, full adapter/change-engine rewrite audit, backup/restore drill, staged fleet migration | Per-tenant snapshot restore before promotion; no mixed-major production fleet |
| **Dependency** (`MariaDB`, `Redis`, `Python`, `Node`) | Upstream EOL (immediate: MariaDB `10.6`), CVE, or Frappe prerequisite | `partner` + `eldon` if licence/cost/in-country hosting (`INF-001`) changes | Licence review (`LEG-006`), `mariadb-upgrade` / cache compatibility test, `ERP-014` + isolation suite (`SEC-004`) | Restore snapshot onto prior service digest before app schema divergence |
| **Security hotfix** | Upstream CVE / active exploit on exposed or tenant-isolation path | `partner` + expedited other-founder / cross-model check | Clean build, targeted exploit/regression check, `ERP-014` sanity, pre-hotfix snapshot | Gateway block/feature disable if fix breaks; snapshot restore if DB touched |

## 5. Upgrade procedure (gates, not dates)

No release advances to the next gate until the current gate passes and is logged ([GATES.md](../GATES.md)):

1. **Branch:** Open a dedicated branch naming the plan or security ID; never push to `main`.
2. **Pin and licence update:** Update image digests, `HRMS_COMMIT`, `engine-pins.json` (read by `verify_dev_bench.py`), [licence-register.md](../legal/licence-register.md), and [NOTICE.md](../../NOTICE.md). Run `LEG-006` counsel review if a licence or boundary changed.
3. **Clean build and static checks:** Run `docker compose build --no-cache engine` and `test_dev_bench_pins.py`. Once `INF-006` and `SEC-007` exist, container image and Python/Node vulnerability scans must pass.
4. **Bench verifier:** Boot synthetic stack and pass `verify_dev_bench.py` (extended to assert MariaDB, Python, Node, and app git commits).
5. **Engine, adapter, and gateway conformance:** Pass real-bench change-engine CI (`CE-SEC-005`), adapter conformance (`BPL-025`/`BPL-027`), Phase-0 proof suite (`ERP-021`), cross-tenant isolation (`SEC-004`), gateway error/path parity (`PLT-024`), and invisibility crawl (`QA-016`).
6. **Compliance and deterministic finance regression:** Pass accounting and tax property tests (`ERP-014`), ZATCA Phase 2 regression suite (`CMP-008`, when built), and bilingual Arabic/RTL PDF print verification (`ERP-007`).
7. **Migration rehearsal:** Run `bench migrate` against cloned synthetic sites spanning supported Blueprint revisions; fail on any unguarded DDL error or data loss.
8. **Backup and restore proof:** Capture a full per-tenant DB + site-files snapshot and verify a timed restore to an isolated instance (`DAT-004`/`DAT-005`).
9. **Staged rollout:** Promote through `synthetic sandbox -> internal canary tenant -> small tenant batch -> fleet`, recording `engine.upgrade_canary_started` and `engine.upgrade_promoted` in the [event stream](../../contracts/events.md). Every active tenant finishes on the same pinned set.
10. **Halt and rollback criteria:** Halt rollout and emit `engine.upgrade_rolled_back` immediately on any failed `bench migrate`, ledger/tax assertion failure, ZATCA rejection spike, gateway 5xx rise, or engine-marker leak. Roll back by restoring pre-upgrade tenant snapshots or applying a verified forward repair ([ADR-0028](../decisions/ADR-0028-recoverable-journaled-change-apply.md) — DDL changes and external fiscal submissions cannot be undone cleanly by app-level inverse alone).
11. **Queued invoice mail after a mail-code change ([ADR-0147](../decisions/ADR-0147-queued-invoice-mail-needs-a-person-behind-it.md), ERP-025):** while the engine's mail queue code no longer fits, every queued mail with a tax invoice ends as `Error` with the code `invoice_mail_engine_changed` and is never sent later by itself. After the fix is deployed, list those rows (Email Queue, status `Error`, error contains the code: a row refused where the engine reads the attachments ends with a traceback that contains it) and send each again by hand, after checking that its sender may still send it. Re-pin the upstream source hashes in `test_erp_025_queued_invoice_email_real_bench.py` (`test_01b`) only after reading the changed engine code.

## 6. Security patch handling

- **Advisory monitoring:** Track [Frappe Security Advisories](https://github.com/frappe/frappe/security/advisories), [ERPNext Security Advisories](https://github.com/frappe/erpnext/security/advisories), [frappe.io/security](https://frappe.io/security) (all accessed `2026-11-14`), MariaDB and Redis security notices, GitHub Dependabot, plus planned `SEC-007` (SBOM) and `INF-006` (image scanning).
- **Maximum exposure rules (no calendar dates):**
  - **CRITICAL or actively exploited CVE** on a gateway-reachable, auth, or cross-tenant boundary blocks new tenant provisioning and non-security deploys until patched, blocked at the gateway (`PLT-024`), or formally risk-accepted by both founders.
  - **HIGH CVE** on an active engine or runtime path gates the next staging-to-production promotion until patched or mitigated.
  - **MEDIUM/LOW or unreachable CVEs** roll into the next scheduled patch train.
  - **Finding (the rules above are PROPOSED and not ratified, Q-27):** MariaDB `10.6` reached Community EOL on `2026-07-06` and receives no security fixes. Under `ERP-024`, the dev bench (`infra/dev/docker`) moved to maintained `mariadb:11.4` (`11.4.13-MariaDB-ubu2404`), leaving `Q-25` open only for founder confirmation on `INF-005` production targeting.
- **Emergency hotfix path:** Apply temporary gateway mitigation (`PLT-024`) first if an upstream fix is unavailable -> prepare minimal pin-bump PR -> pass Gate 3, Gate 4, `ERP-014`/`SEC-004` smoke, and per-tenant snapshot -> canary then fleet rollout -> log outcome with cross-model/other-founder review.

## 7. Interaction with existing rules

- **Engine invisible (`ADR-0016`):** Upgrades may change internal DocTypes or Desk responses. Every bump must leave gateway API routes, error shapes, cookies, headers, emails, and PDFs free of engine markers (`PLT-024`, `QA-016`).
- **No forks and no per-client code (`ADR-0008`, `RULES 20`):** We do not maintain private Frappe/ERPNext forks or leave individual customers on older engine pins. Temporary hotfixes stay minimal upstream-trackable pin bumps until upstream releases merge.
- **Deterministic rigid zone (`RULES 21`, `RULES 30`):** Ledger, tax, rounding, payroll maths, Hijri conversion, and ZATCA payloads stay deterministic code and block any bump whose regression tests fail (`ERP-014`, `CMP-008`).
- **Licence and SaaS boundary (`licence-register.md`, `NOTICE.md`, `LEG-006`):** Every bump re-confirms no `AGPL` dependency entered the image and updates both licence files in the same PR.

## 8. Open questions and founder decisions

- **Existing open items:** `Q-6` (real-workload proof on pinned `v15` set and move policy) and `Q-15` (Redis `7.2.x` licence reading vs Valkey) in [open-questions.md](../open-questions.md).
- **Decisions tracked from this policy (`Q-25`..`Q-27` in [open-questions.md](../open-questions.md)):**
  - `Q-25`: Dev bench moved onto `mariadb:11.4` under `ERP-024` with passing bench tests and `ERP-021` Phase 0 suite (`11.4.13-MariaDB-ubu2404`); confirm `11.4` LTS as the `INF-005` target in review.
  - `Q-26`: Replace duplicated pins across Docker/Compose/verifier with one machine-readable manifest and extend `verify_dev_bench.py` (which now checks MariaDB `11.4.x`) to also check Python, Node, and `frappe`/`erpnext` commits?
  - `Q-27`: Ratify the proposed gate-based security exposure rules and define the trigger rule for planning the Frappe `v15` (`End of 2027` EOL) to `v16` (Python `>=3.14`) upgrade?
