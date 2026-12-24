# Runbook: a gateway audit spool that will not start, or pages

Status: draft (PLT-028 slice 2b-6f; nothing in Seshna uses the spool yet, so this has never been run for real)
Owner: partner

## Purpose
The gateway keeps its security and audit log in local files: `spool-tenant.db` and `spool-preauth.db`, each with a `-wal` and a `-shm` beside it, a `.lock` file and sometimes a marker ([spec](../specs/gateway-audit-spool.md), [spool README](../../services/gateway/spool/README.md)). This runbook is for the person who finds a marker file, or gets one of the pages below. The log may hold records that are nowhere else yet. **The goal is to keep the evidence, never to make the error go away.**

## What you see and what it means
| You see | What it means |
|---|---|
| `<name>.corrupt` | The file was found damaged, gone, cut short, or with its `-wal` gone or replaced, by the check of every write (from the first write of a start on). Every start refuses it on purpose. |
| `<name>.failed` | The file failed closed: a write could not be made safe (an I/O error on `COMMIT`, a failed check of the rows, a late file left behind: reason `late_file_present`; or a reason given by the forwarder). Every start refuses it. Leaving this state is the local half of spec 7.4, **not built yet**. |
| `<name>.wt_stopped.<reason>` | Write-through is stopped for that reason (spec 4.8); sign-in and reads still work. |
| page `main_file_unseen` | The disk did not answer a look (the page names the error, such as `EIO` or `EACCES`). During a start: that start ended, with no marker, and the next start tries again; except a look just after a commit in the usage rewrite, step 5 or TX6, where the start goes on and `ready` stays false until a look passes. While running: writes are refused and the file is not ready until a look passes. At most one page a minute. |
| page `corrupt` or `failed_closed` with a reason | The writer stopped. The reason says why (below). |
| reasons `main_file_gone`, `main_file_cut`, `wal_gone`, `wal_replaced` (page `corrupt`) and `main_file_replaced` (page `fenced`) | Someone or something moved, cut or swapped a file of the log. Found by the check of every write: all but `main_file_replaced` leave `.corrupt`. Found during the open of a start (step 2): none leaves a marker. |
| reasons `corrupt_marker_present`, `failed_marker_present` | A start found `<name>.corrupt` or `<name>.failed` and refused, as it must. Treat the marker as in its row above. |
| reasons `quick_check`, `schema_version`, `owner_instance_or_stream` (page `corrupt`) | Found when a start opened the main file, no marker: SQLite's own check found damage in the main file or its `-wal`; the file has another schema version or no `owner` row; the file names another instance or stream (first check that the gateway was given the right folder and instance id). |
| reasons `sqlite:<code>`, `tx0:<code>` (page `corrupt`), such as `sqlite:SQLITE_CANTOPEN`, `sqlite:SQLITE_IOERR_SHMOPEN`, `tx0:SQLITE_READONLY` | SQLite refused to open the file (`sqlite:`) or the first write of the start (`tx0:`); the code is SQLite's own. No marker. `SQLITE_CORRUPT` or `SQLITE_NOTADB` means the main file or its `-wal` is damaged; these codes can also come from something planted at the `-shm`. Follow the steps below and look at all three files in the copy. |
| reasons `<step>:<code>` (`step4:`, `step5:`, `step7:`, `source_key:`, or a read's name, such as `read_batch:rows_or_ts_missing`) | That step of the start, or that read, hit an error. SQLite's `CORRUPT` or `NOTADB` stops it as `corrupt` without a marker (the main file or its `-wal` is damaged); anything else (also a failed check of the rows during a read) as `failed_closed`, with `.failed`. Follow the steps below. |
| reasons from the check of the rows at start (page `failed_closed`, leaves `.failed`; `open_row_*` can also come from a write while running): `record_*`, `open_row_*`, `chain:*`, `key_sequence:*`, `key_rotation_names_no_key:*`, `key_not_in_used_keys`, `active_key_sequence`, `head_chain_mismatch`, `checkpoint_missing`, `seq_not_contiguous_with_checkpoint`, `text_not_utf8`, `preauth_has_*`, `step4_usage_rewrite:*`, `tx6_failed:*` | The rows in the file do not hold together: changed, missing or out of order. Treat it as possible tampering; the steps below. (`text_not_utf8` met while the start opens the file is `corrupt`, without a marker.) |
| page `key_missing` with `key_missing:<key ids>` | A key that rows of the file were written with does not load. Write-through stops; sign-in and reads go on, and `ready` stays true. No marker. Check the key provider for those key ids; not tampering by itself. |
| page `fenced` with `main_file_replaced`, `read_owner_differs` or `owner.epoch is ...` | Another file is at the path, the file names another writer, or another writer started on it. No marker: step 1 first, before anything restarts. |
| reasons of a write while running: `<tx>:<code>` and `<tx>_commit:<code>` (page `corrupt`, no marker); `<tx>_commit_io_error`, `<tx>_commit_unresolved`, `<tx>_rollback_failed:<code>`, `usage_negative:*` (page `failed_closed`, `.failed`); `truncate_wal:<name>` (page `corrupt`, no marker) | `<tx>` names the write (`tx9`, `tx4`, ...). A damaged file, an I/O error on `COMMIT`, a transaction that could not be ended, or counts that went below zero. Follow the steps below. |
| page `main_file_lost` | A read, or the look at `close()`, found the file gone, cut or replaced; the text says which and whether the `-wal` is left. |
| page `buffered_records_lost`, `refusal_counts_lost` | Records or counts that were only in memory were lost when the writer stopped; the page gives the number. |
| reasons `main_file_symlink`, `wal_symlink`, `main_file_not_regular`, `wal_not_regular`, `journal_not_regular`, `main_file_planted` | Something that is not a plain file (a link, a pipe, a folder) is at a path of the log, or a file appeared there just before the start created it. Someone with write access to the folder put it there. No marker. |
| reasons `journal_without_database`, `file_under_one_page`, `schema_objects` | A `-wal` or `-journal` without its main file; a main file too short to be a database; or tables that should not be there. See "the first start that was cut off" below. |
| other pages (such as `spool_created`, `guard_recovered`, `receipt_rejected`, `usage_mismatch_rewritten`) | Information, not a stop; this table covers the reasons a writer stops for. |
| page `wal_missing_at_start` | An old main file had no `-wal` at start. Either records committed after the last checkpoint are lost (a crash and a deleted `-wal`), or the `sqlite3` tool opened the file and removed the `-wal` after copying it into the main file (harmless). The spool cannot tell which, so it serves and pages **once**: the next start sees a new `-wal` and says nothing. |
| page `marker_withheld` | The writer wanted to write `.corrupt` but the lock file at the path is not its own (or is a link), so the file there may belong to another writer now. No marker was written, so the next start serves what is at the path. |
| page `marker_unwritten_at_close` | A marker could not be written before the process stopped. The next start finds the damage only if its own checks do. |

## Never do this
- **Never delete or rename a marker** to get the gateway serving again. The marker is the only thing that stops a start from serving a damaged or swapped file.
- **Never copy a file back** over the log, or move one in, while any gateway of that instance runs, and never without the decision below. A copy has the same owner row, and the checks cannot always tell it from the original.
- **Never run `VACUUM`** on a running file, and never on the original. It can make the main file shorter, which stops the writer as `main_file_cut`.
- **Never open the originals with the `sqlite3` tool** or any other program. Opening and closing them can empty or remove the `-wal`, which may hold the only copy of the newest records.
- Never put the files, their rows, a tenant name or a full path into a ticket, chat or page. Use ids, sizes and hashes.

## Steps
1. **Stop the gateway instance and switch off its automatic restart first.** After a stop without a marker (`fenced`, `main_file_replaced`, anything found during a start, a running write or `truncate_wal` stopped with a damage code (`<tx>:<code>`, `<tx>_commit:<code>`, `truncate_wal:<name>`), `marker_withheld`) nothing blocks the next start: a replaced or swapped file is then served. Make sure no second gateway starts on the same folder.
2. **Copy everything together, as it is:** the main file, `-wal`, `-shm`, `-journal` if any, `.lock`, every marker and `spool-late.db` if any, into a new folder on another disk. Copy, never move. Record each file's size, time, link count, inode and SHA-256 (link count and inode from the originals, with `ls -li`).
3. **Keep as evidence:** that copy; the pages with their times; the gateway's log lines around them; who had write access to the folder; any backup or tool that touched the volume.
4. **Look only at the copy**, never the originals. A second copy for any tool that writes.
5. **Write down** what you found in the incident record (outside this repo): which page, which reason, which files, sizes and hashes.
6. **Ask for the decision** (below). Leave the originals and the markers in place until it is made.

## Who decides
The on-call person collects the evidence and changes nothing. Whether to remove a marker, restore a file, start a new empty file or replace the instance is decided by the spec owner and the platform owner together, in writing in the incident record; until those roles are named, both founders (provisional, (P)).

## Known gaps (the spool cannot see these)
- **The missing `-wal`:** see `wal_missing_at_start` above; one page, then silence.
- **The first start that was cut off:** a kill, a full disk or a failing look between the creation of a new file and its first commit leaves a file without records that every later start refuses (`file_under_one_page` or `schema_objects`). After the copy of step 2 shows the main file is shorter than one page, or has no `owner` row, and there is no `-wal` with data, the decision may be to remove that new file together with its `-wal` and `-shm` (0 bytes) and any `-journal`: a `-wal` or `-journal` left without its main file makes the next start refuse as `journal_without_database`. Never do it for a file that ever served.
- **Two timed renames** (Eldon's item 12 of #947): another file moved in just before the open and the first one moved back just after it can pass the start; a write after it is then lost at the next restart. It takes write access to the folder and exact timing.
- **`marker_withheld`:** when the lock file at the path is not the writer's own, no marker is written, and the next start serves what is at the path after two pages.
- **D19 (a):** a second gateway that starts between the writer's look at the lock file and its marker gets a marker that is not its own. Very small window; accepted by Eldon on #947.
- **A hard link at the `-wal` or `-shm`** (#1034 M1, Eldon's choice is open): someone who can write in the folder links another file there, and SQLite writes WAL frames or the shared index into that file. Not refused today (a refusal would also stop a healthy start after a hard-link backup). A `-wal` linked to the main file itself destroys the main file: with a store the start ends `corrupt` (`step7:SQLITE_NOTADB`); without one it serves with no page, and at `close()` the main file is left at 0 bytes (pages `corrupt` and `main_file_lost`, marker `.corrupt`) and every record in it is lost. Before copying, record the link count and inode of each original with `ls -li` (it does not open them); a copy always has a link count of 1.
- **A plain `-wal` planted** on an old file in the moment between the start's look that found none and SQLite's first statement is taken as the file's own (`wal_missing_at_start` pages once).
- **The lock file** (`.lock`): an error opening it ends the start with a raw error and no page; any locking error reads "locked by another writer", also when no other writer runs. Nothing is served.
- A pipe swapped in after the start's look at it, a file or `-wal` written over in place with the same inode, and a swapped `-shm` are not found.

## Verification
After the decision is carried out, a start pages `spool_created` (new file) or nothing but its normal pages, `ready` is true, and no marker is left that the decision did not keep.

## Rollback
The copy of step 2 is the way back. Keep it until the decision is closed.
