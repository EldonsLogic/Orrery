# Runbook: a gateway audit spool that will not start, or pages

Status: draft (PLT-028 slice 2b-6f; nothing in Seshna uses the spool yet, so this has never been run for real)
Owner: partner

## Purpose
The gateway keeps its security and audit log in local files: `spool-tenant.db` and `spool-preauth.db`, each with a `-wal` and a `-shm` beside it, a `.lock` file and sometimes a marker ([spec](../specs/gateway-audit-spool.md), [spool README](../../services/gateway/spool/README.md)). This runbook is for the person who finds a marker file, or gets one of the pages below. The log may hold records that are nowhere else yet. **The goal is to keep the evidence, never to make the error go away.**

## What you see and what it means
| You see | What it means |
|---|---|
| `<name>.corrupt` | The file was found damaged, gone, cut short, or with its `-wal` gone or replaced, by the check of every write (from the first write of a start on). Every start refuses it on purpose. |
| `<name>.failed` | The file failed closed: a write could not be made safe (an I/O error on `COMMIT`, a failed check of the rows, a late file left behind). Every start refuses it. Leaving this state is the local half of spec 7.4, **not built yet**. |
| `<name>.wt_stopped.<reason>` | Write-through is stopped for that reason (spec 4.8); sign-in and reads still work. |
| page `main_file_unseen` | The disk did not answer a look (the page names the error, such as `EIO` or `EACCES`). During a start: that start ended, with no marker, and the next start tries again. While running: writes are refused and the file is not ready until a look passes. At most one page a minute. |
| page `corrupt` or `failed_closed` with a reason | The writer stopped. The reason says why (below). |
| reasons `main_file_gone`, `main_file_cut`, `wal_gone`, `wal_replaced` (page `corrupt`) and `main_file_replaced` (page `fenced`) | Someone or something moved, cut or swapped a file of the log. Found by the check of every write: all but `main_file_replaced` leave `.corrupt`. Found during the open of a start (step 2): none leaves a marker. |
| page `main_file_lost` | A read, or the look at `close()`, found the file gone, cut or replaced; the text says which and whether the `-wal` is left. |
| page `buffered_records_lost`, `refusal_counts_lost` | Records or counts that were only in memory were lost when the writer stopped; the page gives the number. |
| reasons `main_file_symlink`, `wal_symlink`, `main_file_not_regular`, `wal_not_regular`, `journal_not_regular`, `main_file_planted` | Something that is not a plain file (a link, a pipe, a folder) is at a path of the log, or a file appeared there just before the start created it. Someone with write access to the folder put it there. No marker. |
| reasons `journal_without_database`, `file_under_one_page`, `schema_objects` | A `-wal` or `-journal` without its main file; a main file too short to be a database; or tables that should not be there. See "the first start that was cut off" below. |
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
1. **Stop the gateway instance and switch off its automatic restart first.** After a stop without a marker (`fenced`, `main_file_replaced`, anything found during a start, `marker_withheld`) nothing blocks the next start: a replaced or swapped file is then served. Make sure no second gateway starts on the same folder.
2. **Copy everything together, as it is:** the main file, `-wal`, `-shm`, `-journal` if any, `.lock`, every marker and `spool-late.db` if any, into a new folder on another disk. Copy, never move. Record each file's size, time and SHA-256.
3. **Keep as evidence:** that copy; the pages with their times; the gateway's log lines around them; who had write access to the folder; any backup or tool that touched the volume.
4. **Look only at the copy**, never the originals. A second copy for any tool that writes.
5. **Write down** what you found in the incident record (outside this repo): which page, which reason, which files, sizes and hashes.
6. **Ask for the decision** (below). Leave the originals and the markers in place until it is made.

## Who decides
The on-call person collects the evidence and changes nothing. Whether to remove a marker, restore a file, start a new empty file or replace the instance is decided by the spec owner and the platform owner together, in writing in the incident record; until those roles are named, both founders (provisional, (P)).

## Known gaps (the spool cannot see these)
- **The missing `-wal`:** see `wal_missing_at_start` above; one page, then silence.
- **The first start that was cut off:** a kill, a full disk or a failing look between the creation of a new file and its first commit leaves a file without records that every later start refuses (`file_under_one_page` or `schema_objects`). After the copy of step 2 shows the main file is shorter than one page, or has no `owner` row, and there is no `-wal` with data, the decision may be to remove that new file; never do it for a file that ever served.
- **Two timed renames** (Eldon's item 12 of #947): another file moved in just before the open and the first one moved back just after it can pass the start; a write after it is then lost at the next restart. It takes write access to the folder and exact timing.
- **`marker_withheld`:** when the lock file at the path is not the writer's own, no marker is written, and the next start serves what is at the path after two pages.
- **D19 (a):** a second gateway that starts between the writer's look at the lock file and its marker gets a marker that is not its own. Very small window; accepted by Eldon on #947.
- A pipe swapped in after the start's look at it, a file or `-wal` written over in place with the same inode, and a swapped `-shm` are not found.

## Verification
After the decision is carried out, a start pages `spool_created` (new file) or nothing but its normal pages, `ready` is true, and no marker is left that the decision did not keep.

## Rollback
The copy of step 2 is the way back. Keep it until the decision is closed.
