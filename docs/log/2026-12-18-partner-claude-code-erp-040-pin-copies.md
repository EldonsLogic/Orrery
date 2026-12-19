# Session log: erp-040-pin-copies

Date: 2026-12-18
Author: partner
Tool and model: claude-code
Model: Claude Sonnet 5.5
Plan IDs: ERP-040

## Summary
The five docs that copied the engine pins now equal `infra/dev/docker/engine-pins.json` (frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8, base image digest, commits), the licence re-read for the INF-006 bump is recorded (no licence changed), and a row-anchored guard test keeps the copies equal.

## Files touched
- `NOTICE.md`: Frappe, ERPNext versions; HRMS "Pinned version" `v15 (planned)` -> `15.64.8` (notes column untouched).
- `docs/legal/licence-register.md`: Frappe, ERPNext versions, the psycopg2 pin claim (`Frappe v15.131.0 pins psycopg2-binary~=2.9.1`), and the re-read record in rule 4 (URLs, accessed 2026-12-18).
- `docs/legal/checklist.md`: row 5 text only.
- `docs/architecture/engine-version-policy.md`: pinned-set table (base image digest, Frappe, ERPNext with commits, Python and Node), intro line, "Single source of truth" (manifest done, not proposed), verifier sentence (gap closed by ERP-040), install-check bands bullet (tag file, accessed 2026-12-18), upgrade step 2.
- `apps/engine/README.md`: Frappe and ERPNext lines with the pinned commits.
- `scripts/tests/test_erp_040_pin_copies.py`: new guard (11 tests).

## What was built
- The guard reads `engine-pins.json` and checks one named row per doc (NOTICE, register incl. the psycopg2 claim, checklist row 5, policy table rows, base image digest, commits and the install-check bullet, README lines). A missing row fails closed. History sentences (for example policy "v15.126.1 on 2026-11-10") and checklist row 10 are not read.
- The pick listed five docs and version strings; the policy table also held a stale base image digest (`6e016c0f...` vs `b0f7ac10...`), the old ERPNext metadata commit, "runtimes not pinned", the manifest called "proposed" and a verifier "gap" the ERP-040 log says is closed. All fixed and, for digest and commits, guarded.
- "Verified" wording from the old versions was not carried over. Tree match for the new frappe and erpnext is cited from the INF-006 log (2026-12-17); the base image row cites its headless smoke test; the install-check bands say they were read from the tag file, not from the running image.
- Decision made: NOTICE HRMS "Pinned version" set to `15.64.8` (it is pinned in the manifest and the register); the "planned" wording survives nowhere else in that row's notes.

## Licence re-read (checklist row 10 step), accessed 2026-12-18
- GitHub licence API: frappe `v15.131.0` MIT (`LICENSE`), erpnext `v15.129.2` GPL-3.0 (`license.txt`), hrms `v15.64.8` GPL-3.0 (`license.txt`); URLs in the register.
- Raw files: frappe `LICENSE` at v15.131.0 is byte-identical to v15.126.0; erpnext `license.txt` at v15.129.2 is byte-identical to v15.124.5. No change.
- `psycopg2-binary~=2.9.1` is still in frappe `pyproject.toml` at v15.131.0 (line 61; was line 62).
- `frappe/database/mariadb/setup_db.py` at v15.131.0 is byte-identical to v15.126.0 (check at lines 102 to 111; the policy said 102 to 109).
- Not done: the pip and npm licence fields of other engine packages (check_licences.py passes, see below), no diff of the Python dependency lists of the two bumps.
- Source: https://raw.githubusercontent.com/frappe/frappe/v15.131.0/ and https://raw.githubusercontent.com/frappe/erpnext/v15.129.2/ (and the v15.126.0 and v15.124.5 tags for the comparison).

## Tests and results
- Red on the untouched worktree (`python3 -m unittest scripts.tests.test_erp_040_pin_copies`): 6 of 11 failed, namely the five per-doc tests (NOTICE, register, checklist, policy, README). The sixth, the history test, was red only because it then called the real (stale) policy; it was rewritten to compare the outcome with and without a history line, and is green on main and after.
- Green after the edits: `python3 -m pytest scripts/tests/test_erp_040_pin_copies.py scripts/tests/test_check_licences.py scripts/tests/test_check_licence_inventory.py -q` -> 61 passed, 15 subtests passed (pytest through `uv run --no-project --with pytest`; system python has no pytest).
- `python3 scripts/check_licences.py`: OK (ran offline). `check_docs.py`: 0 errors, 1 old warning in a 2026-12-07 log. `scan_secrets.py`: 0 hits. `check_repo_hygiene.py`: OK.
- Mutations (doc edited back, guard fails, file restored byte-identical): NOTICE Frappe version, register psycopg2 claim, checklist row 5 ERPNext, policy base image digest, README ERPNext commit, policy "Done" back to "Proposed (`Q-26`)", policy install-check bullet back to `15.126.0`. Also in the suite: stale versions in every doc, a deleted anchor row, a stale HRMS commit, a stale digest; history text outside the rows is not flagged.

## Copies left for their owners (not edited, still name old pins)
- `contracts/engine-rigid-fields.json` (Eldon's lane).
- `.github/workflows/tests.yml` MariaDB image copy (#838 holds that file).
- `components/**/manifest.json` engine-compatibility strings (`trading_ar`, `sales/trading`; need a bench run, `sales/trading` is in #827).
- `docs/legal/checklist.md` row 10 (owned by Eldon, `todo`) still says "Register pins Frappe 15.126.0, ERPNext 15.124.5".
- Engine code comments that cite 15.126.0 as the version a behaviour was read at (correct citations, not pins); the Dockerfile `FROM` copy (needs its own row).
- `engine-version-policy.md` section 3 dated reads (for example `requires-python >=3.10` read 2026-11-14; the v15.131.0 tag says `>=3.11,<3.15`) left as dated history.

## Advisor calls
2: one before building (lane and CI-style check, guard design, extra stale copies, evidence wording) and one before done (CI path-filter gap, two unmutated checks, history test isolation, citation wording); all applied.

## Known gap: when CI runs the guard
`.github/workflows/tests.yml` runs `pytest scripts/tests` only when the `scripts` filter is true, which is `^scripts/` only (check_path at the `scripts=` output). This PR runs it because it changes `scripts/`. A later PR that bumps `infra/dev/docker/engine-pins.json` or edits one of the five docs, with no `scripts/` change, does not run it, which is exactly the drift it should catch. Fix, after #838 (which holds tests.yml) merges: add `infra/dev/docker/engine-pins.json`, `NOTICE.md`, `docs/legal/` and the policy and README paths to the `scripts` filter. Not done here (file not owned).

## Decisions
- None needing a founder. The Dockerfile `FROM` copy is untouched.

## Tokens or cost
Unknown.

## Next step
- Eldon (owner of checklist row 10): update row 10's status text; `contracts/engine-rigid-fields.json`; whoever holds tests.yml after #838 merges: the MariaDB copy.
- Whoever edits tests.yml after #838: the `scripts` filter paths above.
- ERP-040 stays open (Dockerfile `FROM` copy needs the licence gate to read the manifest).

## Fix round 1 (review of Claude Fable 5.2 on head fa1fa08fd, and red CI)
- Red CI (`python-tests`): `contracts/tests/test_blueprint_modules.py::test_rigid_field_list_is_internal_unverified_and_pinned` needs the tags of `contracts/engine-rigid-fields.json` (`v15.124.5`, `v15.126.0`) in backticks in the policy. Fixed in the policy only (contracts untouched): the "Single source of truth" bullet now says the rigid-field list was read from those older tags and must be re-read at the next rigid-list refresh. Test green.
- M1 fixed by guarding: the policy-table rows for change engine, MariaDB, Redis and Python and Node are now read by `scripts/tests/test_erp_040_pin_copies.py` (new test changes each value alone and expects failure); the policy sentence names the guarded rows.
- L1 fixed: Frappe and ERPNext commits are strict (a dropped or 7-character commit now fails) in the policy and the README.
- L2 fixed: "on `linux/amd64`" removed (the INF-006 log names no architecture); the smoke test is stated as run on the image built from the base.
- L3 fixed: section 3 header says "unless a bullet gives its own date"; the `requires-python` read now notes `v15.131.0` says `>=3.11,<3.15` (pyproject line 7, accessed 2026-12-18).
- L4 fixed: the test docstring says dated URL citations and the bench-state paragraph are outside the guard on purpose.
- M2 (CI path filter) and L5 (checklist row 10, Eldon's) not changed: `.github/workflows/tests.yml` is held by open PR #838 and row 10 is Eldon's; the follow-up stays in "Known gap" above.
- Tests: contracts and ERP-040 guard 357 passed; licence tests 50 passed.
