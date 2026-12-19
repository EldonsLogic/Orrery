# Session log: erp-040-from-manifest

Date: 2026-12-19
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: ERP-040

## Summary
The engine's base image digest is now written once, in `infra/dev/docker/engine-pins.json`. Compose and both image workflows pass it to the Dockerfile as a build argument with no default, the licence gate resolves it from the same file, and the pin-copy guard runs in CI when only the manifest or one checked document changes. No version or digest changed.

## Files touched
- `infra/dev/docker/engine-pins.json`: the value moved from `x-pins.base_image` to `services.engine.build.args.ENGINE_BASE_IMAGE`, so Compose can take it with `extends`.
- `infra/dev/docker/Dockerfile`: `ARG ENGINE_BASE_IMAGE` without a default, `FROM ${ENGINE_BASE_IMAGE}`, and a first build step that stops unless the argument equals the manifest value and is a full digest.
- `docker-compose.dev.yml`, `docker-compose.headless.yml`, `isolation/docker-compose.isolation.yml` (worker): `extends` the manifest's `engine` service.
- `.github/workflows/engine-image-licences.yml`, `engine-image-vulnerabilities.yml`: read the value from the manifest with `jq -er` and pass it.
- `.github/workflows/tests.yml`: the five checked documents start the workflow (pull request and push); one new step runs the pin-copy guard on every run.
- `scripts/check_engine_image_licences.py`: accepts one variable FROM (below); every external FROM must carry a full sha256 digest.
- Tests: `scripts/tests/test_check_engine_image_licences.py`, `scripts/tests/test_erp_040_pin_copies.py`, `infra/dev/docker/tests/` (`test_erp_040_pin_manifest.py`, `test_dev_bench_pins.py`, `test_hrms_build_pin.py`, `test_engine_entrypoint.py`). README of the bench.

## What the licence gate accepts
Only a whole `${ENGINE_BASE_IMAGE}` (or `$ENGINE_BASE_IMAGE`), declared by a bare `ARG` before the first FROM, with a digest-pinned value in the `engine-pins.json` beside that Dockerfile. Any default (empty or quoted too), partial name, other variable, undeclared variable, or missing or broken manifest fails. The resolved image still needs its register row.
Stricter than before: a literal `FROM name:tag` now fails too. The repo has one Dockerfile, so nothing else is affected.

## Tests and results
- Licence gate and image inventory suites: 85 pass. Pin-copy and workflow filter suites: 27 pass. Gate on the repo: OK.
- Dev bench suite: 167 run, 11 skipped, 2 errors. The same 2 errors occur on an untouched copy of main (162 run, 10 skipped): the local pydantic is too old to import the engine adapter.
- Mutations in scratch copies: 19 of 19 turned the named test red; the unchanged copy was green. They cover the gate rules (6), the Dockerfile default and both parts of its check (3), each compose file (3), a tag-only manifest, both image workflows (2), and the `tests.yml` trigger, step, step condition and MariaDB image (4).
- The Dockerfile's check, run with `docker run` in the pinned base image: passes for the manifest value, fails for `frappe/erpnext:v15` and for an empty value.
- BuildKit without the argument stops: `base name (${ENGINE_BASE_IMAGE}) should not be blank`.

## Limits
- The image was not built here (brief). The full build is unproven until CI builds it. `engine-image-vulnerabilities.yml` and `real-bench.yml` build it on the pull request; the licence and SEC-004 workflows run only weekly or by hand.
- The new mismatch build test needs `BENCH_BUILD_INTEGRATION=1` and was not run.
- The build's own check runs inside the base image it was given, so it catches mistakes and drift, not a hostile image that fakes its Python.
- `scripts/engine_image_inventory.py` was not edited: it calls the gate's resolver without a manifest path, which defaults to the repo's manifest. A test covers it.
- A change to only one of the five documents now starts the Tests workflow; `apps/engine/README.md` also selects the suites that watch `apps/engine/`.

## Decisions
- None.

## Advisor calls
One before building (shape, refused cases, tests that would break), one before done.

## Tokens or cost
Unknown.

## Next step
ERP-040 can close after merge. The policy document and the pre-commit hook each need a one-line follow-up (listed in the pull request).

## 2026-12-19: review round 1, fixes (Claude Opus 5.5)
Review by Claude Sonnet 5.5 at `b211f022f`: 1 Medium, 6 Low. This section replaces the "Next step" above and the claim that "any default" failed.

- **M1 (hidden default), fixed.** The review's four spellings were real. Cause: the gate split and joined lines differently from Docker. Now only comments, blank lines and the exact `ARG ENGINE_BASE_IMAGE` may stand before the first FROM. Anywhere in a Dockerfile the gate also refuses control and line-separator characters, a lone CR, a BOM, an `# escape=` directive, a blank line inside a continued instruction, and a final backslash Docker does not treat as a continuation. Continued lines are joined with nothing in between, as Docker does. The bench test has its own line-by-line check.
- **More spellings found while probing.** New in this PR and now refused: lone CR, indented `# Escape =`. Already accepted on main and now refused: `FRO\` + `M evil`, `FROM bench\` + `evil`, the same with a blank line, a line ending in two backslashes or in a backslash and a no-break space before `FROM evil`, a BOM before `FROM evil`.
- **L1, fixed.** The `$` rule still applies to ARG lines after the first FROM. It has a test and its own message.
- **L2, fixed.** The inventory script reads the manifest beside `--dockerfile`.
- **L3, L4, fixed.** Policy sentence corrected; the pre-commit licence hook also runs on `engine-pins.json`.
- **L5, no change.** The check must run before anything else on the base. A bind mount would not help: the check's own cache key still changes and every later step follows it (from how BuildKit chains cache keys; not measured).
- **L6, fixed.** `# check=skip=InvalidDefaultArgInFrom` on line 1 of the Dockerfile. `docker buildx build --check` showed the warning before and not after.

Tests: gate and inventory 92 pass; pin copies and workflow filter 27 pass; pin manifest and bench pins 10 pass; dev bench suite 167 run, 11 skipped, the same 2 pydantic errors. The new tests fail on `b211f022f` (41 failures, subtests included). Mutations: 18 of 18 red, unchanged copy green. 18 bad spellings were compared with what Docker reads (`--call=outline`, nothing built): the gate refuses all 18.
Still not analysed, all older than this PR: a heredoc body that contains a FROM line with a stage name, `COPY --from=<outside image>`, and `# syntax=`.
Advisor calls: two (before the approach, before done).
Next step: fix check by the reviewer, then Eldon's review.

### Corrections to the evidence above (same day)
- Docker's own reading: 15 of the 18 bad Dockerfiles loaded the wrong image in the comparison run. The other 3 (`FRO\` first, a BOM, `# escape=` before a hidden FROM) had it in an unused stage or did not parse; separate single-stage probes showed that each of the three spellings does load it.
- The bench test: with the indented hidden default added to the Dockerfile of `b211f022f`, that version's gate and test both passed; the new test fails. The 41 failures include the gate and inventory tests only.
- The `--check` comparison was repeated with the base image given, so that the check completes: 1 warning before, none after.
- One test string changed (`LABEL x=1\` without the space), so that it is a file Docker accepts. The gate suite was run again: 77 pass.
