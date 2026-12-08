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

## Review round 1 (cross-vendor, Codex): Mediums and the Low fixed
- Unregistered permissive packages: every pip inventory entry now needs a register row (QA-028 and research rule 7); the test that required the opposite is replaced.
- Row clears unreviewed metadata: an id outside the allow-list passes only when the row names that id or a policy exception covers the package; a WITH operand must be in `withExceptions`; free text is judged by the ids it names; only missing metadata (empty, NONE, NOASSERTION, UNKNOWN) falls back to the row, and only when the row records the inventory version.
- Basename image match: an image layer matches a row by canonical source (registry and path; Docker Hub spellings normalised; tag and digest dropped), a clone or get-app URL must be a source the row records, and the clone source, not its destination folder, names the app. A forbidden basename still fails under any namespace. Tags and digests are not compared with the register's pinned version.
- Low: the pre-commit hook now also runs when `scripts/check_licences.py` changes.
- Free text naming GPL (`GPLv3`, `General Public License`) is read as GPL even beside a permissive word; a clone or get-app argument that is not a bare name must match a recorded source.
- Tests: now 57 in the file (the 36 above plus new ones for the findings). The Decisions bullet above on allow-listed pip packages is superseded: every pip package now needs a row.
- Not touched: the High (CI scans the Dockerfile text only) waits on a founder scope decision.

## Founder decision on the review High (partner, 2026-12-06: "Proceed with the recommendations", option A)
- This PR is the static (Dockerfile and text) gate only. CI runs `scripts/check_engine_image_licences.py` without `--apps`, `--pip` or `--layers`.
- The real image inventory (installed apps, pip packages, layers of a built image) moves to the new plan row QA-043 (G1, partner, todo, depends on QA-028 and CE-SEC-005). QA-028 stays `done` as the gate and tests; its row text now says so.
