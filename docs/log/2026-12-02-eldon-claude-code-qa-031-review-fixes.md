# Session log: qa-031-review-fixes

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-031

## Summary
Fixed the partner's six review findings on PR #435 (QA-031): SPDX validation with blockedAnywhere and withExceptions, npm report reconciled against web/pnpm-lock.yaml, Python includes and pins, register section 1d row matching, web.yml triggers, and explicit not-covered statements. 33 tests pass; the real repo passes with the pnpm 10.34.9 report and lockfile.

## Files touched
- scripts/check_licences.py, scripts/licence_policy.json, scripts/tests/test_check_licences.py: the fixes and tests (written first)
- .github/workflows/web.yml: register path trigger, `--lockfile pnpm-lock.yaml` (from working-directory web)
- docs/legal/licence-register.md: section 1d rewritten (rules, not-covered list, one row per exception, new sharp-win32 and sharp-wasm32 rows)

## Decisions
- platformPackages licences were verified from the npm registry (`npm view <name>@<version> license`, 2026-12-02) for every platform package in web/pnpm-lock.yaml, not from node_modules (only darwin-arm64 builds are installed here). Result: @img/sharp-* Apache-2.0, @img/sharp-libvips-* LGPL-3.0-or-later, @img/sharp-win32-* Apache-2.0 AND LGPL-3.0-or-later, @img/sharp-wasm32 Apache-2.0 AND LGPL-3.0-or-later AND MIT, @swc/core-* Apache-2.0 AND MIT, lightningcss-* MPL-2.0, @next/swc-*, @parcel/watcher-*, @rolldown/binding-*, fsevents, @emnapi/*, @napi-rs/wasm-runtime, @tybys/wasm-util MIT.
- "Platform-restricted" is os/cpu/libc in the lockfile packages section, or `optional: true` in snapshots (needed for @img/sharp-wasm32 and the wasm runtime packages, which have no os/cpu field). Beyond the brief.
- New LGPL exceptions (sharp-win32, sharp-wasm32): libvips ships inside those packages, linkage UNVERIFIED; not installed on Linux CI or macOS. Register rows say review before any Windows or wasm build ships.
- Python: exact pins must be a recorded version; a non-exact spec inherits the per-name licence (recorded per name, not per release). Pydantic, pymysql, flit_core are unpinned with no recorded versions.
- Exceptions now have one register row each (BlueOak split into minimatch and isaacs) so keys stay unique.
- Not covered (stated in the script docstring and register 1d): transitive Python dependencies, Dockerfile and workflow pip installs, engine image apps (QA-028).

## Tokens or cost
Unknown.

## Next step
Partner re-review of PR #435 (QA-031). QA-027 (Python lockfile inventory) and QA-028 (engine image apps) remain open; the ADR-0076 and ADR-0074 questions in the review are founder decisions.
