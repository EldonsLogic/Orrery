# Session log: plt-011-releases-on-disk

Date: 2027-01-01
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 part 7 (Q-1044, option A; no migration): a release the budget database did not confirm is written to disk
before `release` raises, and the next gateway process that starts with the same folder takes it up into the list its
sweep and reservations write down. A file goes only once the database confirmed its release. Off by default: a store
built without a release journal behaves as before and says so once at its start. Built on part 6 (#1268).

## Files touched
- services/gateway/release_journal.py (new): one small signed file per release (ids, region, environment, the
  gateway's time of the release, key id), the audit spool's keys, MAC helpers and file checks reused; one writer thread
  per process, writes and removals in order; a lock file per process; take-up of every owner whose lock is free; torn,
  changed or foreign files set aside or left in place, one error line each per start.
- services/gateway/budget_postgres.py: `release_journal=` on the store; the time of the release taken when `release`
  is called; a kept release queued to disk with it and waited for outside the lock (bounded); a confirmed release's
  file removed, a refused one set aside; take-up before the store serves; `close` says which releases stay on disk.
- services/gateway/README.md: "Releases on disk" (what is kept, where, for how long, who can read it, what is still
  lost), the sentences that said it was not built.
- docs/decisions/ADR-0138: decision 4, the sentence that said it was not built, and what part 7 adds.
- Tests: test_plt_011_release_journal.py (new; crash tests kill a real child process at each step of a write, a
  take-up and a removal), test_plt_011_postgres_release_journal.py (new).

## Decisions
- A journal of its own, not the audit spool's SQLite file: a release is four ids and a time, and the spool's file
  machinery (schema, chain, admission, drain) is built for audit records. The keys, the MAC helpers and the file checks
  are the spool's, so there is no second copy of either.
- One file per release instead of an append log: a removal is one unlink, with no removal record to sign, no
  compaction and no torn line glued to the next one.
- The start goes on when a file is torn or foreign: the file is kept for a person, and stopping would refuse every
  tenant's calls.
- Records of another region, environment or format version, or under a key that does not load, are left in place, so
  the store they belong to can still take them up.
- The current key is loaded once at the start: a secret store that is out together with the database never stops a
  write. A new key is used from the next start.
- A file that cannot be read now (an error other than a link), or whose rename aside fails, is left under its name for
  a later start, never set aside by mistake.
- A `close` whose writer did not finish keeps its locks until the process ends, so no start takes up a file that is
  not whole yet. A new lock file another start took first is replaced by a fresh id.

## Tests
- PostgreSQL 17, `REQUIRE_PG_TESTS=1`: every `test_plt_011*.py` green, none skipped; the rest of the gateway tests
  green. Each new check switched off once in a copy: 35 of 35 caught by a named test.

## Fix round 1 (first full read of #1270)
- Every sweep now takes up the releases on disk of processes gone since the start, before it writes down or charges
  anything, with the room left; so a replacement that starts before the old process stops keeps the old process's
  releases. A take-up that fails is logged once and never stops the sweep. An owner whose files are only for another
  store is looked at once per process, and each owner is named once per process; one take-up reads a bounded number
  of records (the ones it takes, and 1,000 others). What would pass the 10,000 is taken up in parts.
- A write that failed or did not fit in the line, and a removal that failed or did not fit, are owed and queued again
  by each sweep (at most 256); a removal asked for beats a write of the same release. A file is forgotten only once
  its removal worked; a write that finds its own half file replaces it.
- The write is queued before the store's second try, and removed if that try lands. The error line says "not yet on
  disk" while the write may still land. `close` names the releases not on disk in one line; a release that fails while
  the store closes is reported in the same words.
- The size check on reading a record is gone (the read itself is bounded; the check protected nothing more). The lock
  file clean-up stays: it is correct and tested, and the sweep's take-up relies on it.
- README: the two supported setups (one shared folder per host, or a volume of its own per process with the old
  process stopped first), what each keeps and can lose. Run book (gateway-audit-spool-markers.md): a section for
  budget release files set aside. ADR-0138 decision 4: the sentences the fix made untrue.
- Tests: 31 new tests; 26 fail on the code before the fix, the other 5 guard behaviour that was already right (a
  process still running, room that came back, a link or bad fields in a record, a big file, a second copy) and fail
  when their check is switched off. Each new guard switched off once in a copy: 35 of 37 caught; the 2 others are a
  second closed check with the same effect as the first, and the read bound, which only bounds memory.

## Fix round 2 (fix-check of fix round 1, five Lows)
- The line about records left in place is now one line per owner, with that owner's own counts and its id; the line
  about records left for room names its owner too. An owner is named once per process in each line, so an owner
  named for room is still named when a record of it is later left in place.
- A take-up returns what it registered on any error, not only a disk error, and says it once until a take-up finishes
  again. A record whose body cannot be parsed, for any reason, is torn like any other: set aside, and the take-up goes
  on, also at the start.
- README: what a failed take-up did not read, or could not read now, is not protected meanwhile.
- Removals the disk refuses are said in one error line per sweep, and at `close`, with the count and the first 20
  operation ids, not one line per file. A folder sync that fails after a take-up registered records, for any reason,
  no longer loses what it registered.
- The branch "a write that finds its file already on disk is done" is taken out: a release is written once (the
  store queues each release at most once, and a write is owed only when it failed, before it counts as on disk), so it
  protected nothing that can happen.
- Tests: 13 new (11 without a database, 2 on PostgreSQL) and 3 changed; 7 of the new and the 3 changed fail on the
  code before this round, the other 6 guard checks that were already right (the retry limit of 256 in the journal and
  in the sweep, the fork check at the start of a take-up, and the three lock-file clean-ups) and fail when their check
  is switched off. Each new or changed check switched off once in a copy: 21 of 21 caught by a named test.
