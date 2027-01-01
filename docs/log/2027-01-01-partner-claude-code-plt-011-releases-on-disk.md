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
