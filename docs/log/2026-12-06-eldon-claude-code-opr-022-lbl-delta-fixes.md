# Session log: opr-022-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: OPR-022

## Summary
Fixes from an independent review of #472, tests first. D1: when `delete_expired` errors the store may have committed, so `_purge` now counts the rows as purged in the cap window and keeps the override grant and cap halt only when a re-read shows every due row still stored (a failing re-read counts as removed). D3: a standing clock halt is cleared only when no expired row waits, so a backward reading with rows still expired no longer clears it and re-alerts. D2: risk R-035 (cap halt with floor 0 and no override) and doc notes, including the dead-code note for the reveal limit settings, codes and audit types until OPR-023. New refusal code `not_available` (English and Arabic text in `messages.py`) for `admin_reveal` and `allow_one_purge`; `admin_list` keeps `not_admin`.

## Files touched
- services/operate/memory/service.py, errors.py, messages.py, tests/test_memory.py
- docs/architecture/tenant-memory.md, docs/risks.md

## Decisions
- No ADR: small fixes inside the accepted OPR-022 design. The Arabic for `not_available` still needs the native-speaker review noted in `messages.py`.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Re-review of #472; OPR-023 after ADR-0091 is Accepted.
