# Session log: erp-040-engine-pin-manifest

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5; advisor Opus 5.5
Plan IDs: ERP-040

## Summary
The dev engine's pins now live in one file, `infra/dev/docker/engine-pins.json`, and the bench verifier fails when MariaDB, Python, Node or the frappe, erpnext or HRMS source does not match it (Q-26). No pinned version changed.

## What and why
- Compose reads the MariaDB and Redis images from the manifest (`extends`), so the dev and headless files hold no pins.
- The Dockerfile reads the HRMS tag and commit from the manifest. The `HRMS_COMMIT` build argument is gone; the build still stops on a commit mismatch.
- One copy remains outside the manifest: the base image digest on the Dockerfile `FROM` line. The licence gate (`scripts/check_engine_image_licences.py`, QA-028) refuses a `FROM` built from a variable. A test fails if the two differ.
- The base image ships frappe and erpnext without git data, so there is no commit to read. The verifier computes the git tree of each source directory in the container and compares it with the tree of the pinned commit. On 2026-12-10 both directories in the pinned image matched the upstream trees exactly (https://github.com/frappe/frappe, tag v15.126.0; https://github.com/frappe/erpnext, tag v15.124.5). Files excluded by the app's `.gitignore` are not compared.
- Python 3.11.18 and Node 22.23.4 were read from the pinned image; they are recorded, not chosen.

## Files touched
- `infra/dev/docker/engine-pins.json`: new manifest.
- `infra/dev/docker/Dockerfile`, `.dockerignore`, `docker-compose.dev.yml`, `docker-compose.headless.yml`: read the manifest.
- `infra/dev/docker/verify_dev_bench.py`: expectations from the manifest; new frappe, erpnext, Python and Node checks.
- `infra/dev/docker/tests/`: new `test_erp_040_pin_manifest.py`; updated verifier, HRMS build-pin and entrypoint tests.
- `infra/dev/docker/README.md`, `.env.example`, `run_real_bench_ci.py` (docstring only): point to the manifest or drop a copied version.

## Tests run
- `python3 -m unittest discover -s tests` in `infra/dev/docker`: 132 tests, OK, 10 skipped (they need a live bench or an opt-in flag).
- `BENCH_BUILD_INTEGRATION=1 python3 -m unittest tests.test_hrms_build_pin`: OK (a wrong commit in the manifest stops the build).
- Live throwaway bench on `linux/amd64` with one new synthetic site: the verifier passed (MariaDB 11.4.13); after appending one line to a frappe source file in the container it failed with the frappe mismatch message. The stack, volumes and images were removed.
- `check_engine_image_licences.py`, `check_licence_inventory.py`, `check_no_engine_imports.py`, `check_repo_hygiene.py`, `check_docs.py`: pass (docs check has one warning in an older log).
- Not run: the full `run_real_bench_ci.py` suite (CI runs it on the PR) and the SEC-004 live isolation suite (weekly or manual, not on PRs).

## Decisions
- None. Q-26 already answered the design.

## Tokens or cost
Unknown.

## Next step
- Copies of the pins outside this row's paths still exist and were not edited: `.github/workflows/tests.yml` (MariaDB image), `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py`, `apps/engine/README.md`, `docs/architecture/engine-version-policy.md` (also still calls the manifest proposed), `docs/legal/licence-register.md`, `NOTICE.md`, `contracts/engine-rigid-fields.json`, component manifests.
- Removing the `FROM` copy needs the licence gate to resolve the manifest; that is a change to a shared script and needs its own row.
