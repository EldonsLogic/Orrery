# Session log: qa-028-engine-image-licences

Date: 2026-12-06
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (implementation child), Claude Opus 5.5 (coordinator, commit and PR)
Plan IDs: QA-028

## Summary
Adds the QA-028 engine image licence gate (ADR-0074 rule 7): installed apps, pip packages and image layers fail when their licence is blocklisted or they have no licence-register row; GPL allowed only for ERPNext, HRMS, webshop and MariaDB, each still with a register row.

## Files touched
- scripts/check_engine_image_licences.py: the gate (reuses scripts/check_licences.py policy). Static mode reads Dockerfiles (FROM layers, `bench get-app`/`install-app`, pip installs); runtime inputs `--apps`, `--pip`, `--layers` for a built image.
- scripts/tests/test_check_engine_image_licences.py: 36 tests.
- .github/workflows/ci.yml, .pre-commit-config.yaml: step and hook (Dockerfile, apps.txt, register, policy changes only).
- docs/PLAN.md: QA-028 done.

## Decisions and interpretations (for review)
- A pip package with an allow-listed licence (MIT, Apache-2.0, BSD, ISC, MPL-2.0) needs no register row (a row per transitive dependency is not workable); apps and layers always need a row. Raw pip metadata is scanned for blocklisted licence text before SPDX parsing.
- "Proprietary" passes only for our own change_engine. Forbidden names come from register section 2 and fail closed on a same-named pip package.
- Size: about 670 lines in one check plus its tests, above the ~400-line guideline; kept as one PR because the check and its tests do not split usefully.

## Known gap
- CI checks the Dockerfile statically only. Nothing in CI yet feeds the runtime inputs from a built engine image, so the image's transitive pip packages are not checked in CI. Wiring that into real-bench.yml needs a follow-up row.
- Not parsed: `bench --site X install-app`, `COPY --from`, compose-file images, apt packages, apps installed by scripts the Dockerfile calls, build ARGs (a variable FROM fails closed).

## Tokens or cost
Unknown.

## Next step
Follow-up row to feed a built image's `bench list-apps` and pip inventory into this gate in real-bench CI. Cross-vendor review (Codex).
