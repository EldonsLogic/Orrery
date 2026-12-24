# Session log: inf-019-restore-hardening

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Opus 5.5), builder sub-agent of the DevOps thread
Plan IDs: INF-019

## Summary
Fix round 1 for PR #993 (INF-019 slice 2, merged as approved): the review findings of the Sonnet 5.5 reviewer and of Eldon's review, as a PR of their own. Tests written first; every fix proved live on projects seshna-foundation-s2a and -s2b.

## Fixed
- Signals: SIGTERM and SIGHUP take the same path as Ctrl-C; while the stack starts again, INT, TERM and HUP are ignored and its Docker commands run in their own session; a failed restart says the stack may be stopped (run start) and keeps the first error. SIGKILL is in the README. Ctrl-C texts per command, true now.
- Load: `--binary-mode --sandbox`. Both flags were tried alone on the 11.4.13 client: each blocks a `\!` line (the load stops with exit 1); without them the line ran. Both are kept.
- Packet size: 1G for the server (overlay), the dump and the load. How chosen: the server limit decides the largest row the engine can write, and the dump doubles binary values (hex), so no single value covers every row; 1G is the largest MariaDB accepts, so every text row and every binary value up to about 512 MiB restores (README).
- `pipe()` errors go to a private unnamed temporary file; only the tail is read.
- FLOAT columns refused before anything stops (the site has none).
- Dump without comments (the old database name was in them). End check: the footer line `SET SQL_MODE=@OLD_SQL_MODE` in the last 1000 bytes, plus the dump's exit code. The first choice, `SQL_NOTES`, is not written by the 11.4 client: caught live, not by a test.
- Leftover `.part` folders of the project are removed at the next backup and named.
- Site files hashed on the site volume (read-only container, no network) while the engine is stopped; the manifest holds those hashes and the backup fails if the archives differ.
- `site.json` keeps only `encryption_key`; other settings are named and left out at backup, and refused at restore. A `site.json` that is not JSON, or wrong types under `apps`, is a plain refusal before anything is created.
- Missing tests added (pipe exit code and timeout, version check inside restore, settings check, busy check in backup, empty tables, private folder, archive against manifest). README: indexes, schema and AUTO_INCREMENT only through the dump's hash; restore only your own backups.
- Found when the PR was prepared (Claude Opus 5.6): the handlers for SIGTERM and SIGHUP were not put back after a backup, and the test for it passed only because an earlier test had left them changed. Both corrected.
- Found live: the engine's image id from `compose ps` can be gone after a rebuild; the hashing uses the container's image tag.

## Review round 2 (Claude Sonnet 5.5, own drill, at a13468429)
No Blocker, High or Medium; every earlier finding closed. Backup 16.8 s, restore 166.6 s, 868 tables and 10 files match; a closed terminal (SIGHUP) during the dump, and SIGTERM and Ctrl-C during the restart, left all six services running. Its Low on the clean-up of leftover folders is fixed: only a folder named like an unfinished backup is removed, never a file, a link or another folder. Two Lows need no change: a cut dump that keeps its last lines passes the footer check but not the dump's exit code, and file names that are not UTF-8 are stored escaped in the manifest (backup and restore matched).

## Corrections to the earlier log (2026-12-24-partner-claude-code-inf-019-restore-drill.md)
- Its first version said "21 offline tests"; there were 24 at the end.
- The Ctrl-C claim ("leaves no finished folder and has started again what it stopped") was not true for a Ctrl-C during the restart or for SIGTERM. Both are handled now.

## Live results
- Backup with a 9 MB binary row (synthetic drill table) and an 11 MB note: 16.9 s, 41 MB dump, old database name in 0 lines, only `encryption_key` kept, the extra setting named.
- Restore into B side by side with the signal tests on A: 178.8 s, 855 tables and 2 site files match; the 9 MB row and the note have their original hashes; drill values (Arabic text, public and private file, decrypted value) and B's own admin password correct.
- Ctrl-C to the process group during the dump: exit 130, no `.part` left, all six services running. Ctrl-C to the group 3 s into the restart: ignored, backup complete, exit 0, all running. SIGTERM during the dump: exit 130, no `.part`, all running.
- Crafted backup with `\! touch` after the first line (manifest hash updated): refused at the load ("Unknown command"), the file was not created, marker kept, no worker or scheduler.

## Deliberate breaks
36 breaks of safety points, each turned a test red (the SIGTERM handler break kills the test run itself).

## Not checked
- A row over 512 MiB of binary; a cold image build; a second SIGTERM during the restart from another shell.

## Next step
Eldon's review.
