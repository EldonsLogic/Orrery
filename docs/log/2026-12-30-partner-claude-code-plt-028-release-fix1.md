# Session log: plt-028-release-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-028

## Summary
Fix round 1 of the founders' release of an audit file that cannot be proven whole (review 6552501954, findings F1 to F9): a file never drained is now tied to its instance by its owner row, or the release names its folder; a note is enough only where every entry was read; the caller's facts are named; the tests guard each shared field, the resumed tell and the marker's release id. Then both founders' answers to the two questions of the release: a release kept as a sealed copy is refused in code until the storage exists. Builder sub-agent of the coordinator; three advisor calls.

## Files touched
- services/gateway/spool/destroy.py: owner row read with no drain (`destroy_file_of_another_instance`, gap `owner_unread`); folder matched; release id in `files_gone` and `stopped`; docstrings say what the caller proves.
- services/gateway/spool/release.py: `NOTE_COVERS` (when a note is enough), `SEALED_COPY_STORAGE` = False (`release_no_sealed_copy_storage`), `folder`, references compared case-folded, gaps compared sorted in both places and in the release id, ASCII digits in the time.
- services/gateway/tests/test_plt_028_audit_spool_release.py: tests for F1 to F9.
- docs/specs/gateway-audit-spool.md: 7.4 step 3a and the GLB-T102 row.
- docs/security/data-retention.md: section 11, the sealed copy row (no such storage yet; the software refuses).
- docs/open-questions.md: Q-1028, the two answers.

## Decisions
- None by this session. Both founders answered the two questions of the release (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202453846), option (a) for both: the partner, 2026-12-29, "A as recommended for all." to a list of cards (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202925967); Eldon's side: approved on recommendation, on Eldon's general word of 2026-12-30 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930). Built as answered.

## Tokens or cost
Unknown.

## Next step
PLT-028 stays `doing`: the re-read of this round by the same reviewer model; README point 21 and the runbook step after #1172 merges; the storage for sealed copies (then a reviewed change of `SEALED_COPY_STORAGE`).
