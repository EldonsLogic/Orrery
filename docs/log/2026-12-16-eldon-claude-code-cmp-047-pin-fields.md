# Session log: cmp-047-pin-fields

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-047

## Summary
Built the registry pin writer (`PinRegistry`): the control plane's `check_upgrade` and `rollback` caller with live floor and index checks, compare-and-set on every write, cohort and site-class rules on registry rows and a never-lowering floor whose digest is computed from the verified index; the scheduler now passes `expected_version`. CMP-047 stays `doing`.

## Files touched
- services/control-plane/packupgrade/pinregistry.py: new, the pin-side writer (contract 0.5.0 assumption 14, ADR-0094).
- services/control-plane/packupgrade/ports.py, fakes.py: `PinStore`, `IndexHistory`, `StoreConflict` and their fakes; `check_upgrade` gains `expected_version`.
- services/control-plane/packupgrade/scheduler.py: passes the recorded `fromVersion` as `expected_version`.
- services/control-plane/packupgrade/README.md: section for the writer and what is still open.
- services/control-plane/tests/packupgrade/test_pinregistry.py: 39 tests (floor refusals, lost-update races, cohort rows, schema checks of written records, scheduler wired to the real writer).

## Task trail
- Checked origin/main and open PRs: no CMP-047 pin-field code or PR.
- Advisor (Opus) before the approach: rate-limited, not consulted.
- Security review by a different model (Sonnet subagent): 3 Medium (audit id collision across tenants, a refusal returned when a row or floor write's outcome was unknown, pre-release versions crashing), 3 Low (malformed store records crashing, audit intent without an outcome, unpinned row moved into production). All fixed with tests.

## Decisions
- None new. Refusals carry `code` and `permanent`; transient codes listed in the README.

## Tokens or cost
Unknown.

## Next step
CMP-047 remainder: overrides, `compatibilityRange` and `migrationRequired` checks; authoritative answer and cancel for a forward request id with the roll-back-wins race test; scheduler use of `permanent`; scheduled roll-back approval binding check; tenant-side `country_pack.pin_changed` event; initial and repo pins. Real store with CMP-054.
