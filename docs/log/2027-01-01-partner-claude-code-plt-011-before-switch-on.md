# Session log: plt-011-before-switch-on

Date: 2027-01-01
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 part 5 (migration 0009): what has to hold before a gateway may start the budget housekeeper, where no founder
answer is needed. The housekeeper's sweep counts the sweeps that kept releases hold back per process; the
administrator steps refuse a "who" or "why" that only looks filled in; the settle step lists a tenant none of whose due
charges was tried yet first; the housekeeper raises the alarm for a thread that has ended without `stop()` and for a
charge the store refused for its content, and its waits have bounds. Built on part 4 (#1245, merged).

## Files touched
- services/gateway/migrations/0009_before_switch_on.sql (new): refuses every version but 8, one transaction, no
  signature changed and no new right for the gateway's login. `looks_blank` (administrators only) and its use in
  `write_off_release` and `write_off`; the new order of `due_tenants`; the rights stated again.
- services/gateway/budget_postgres.py: the sweep's count of held-back sweeps (per process; which sweeps count; the
  third goes on and starts a new count); a failed call keeps its SQLSTATE class on the error, never its text; the
  probe asks whether the database takes writes; `refused_charges()`.
- services/gateway/budget_store.py: `refused_charges()` on the port, (0, None) by default.
- services/gateway/housekeeper.py: thread bodies log any error by class only, so Python's thread hook prints nothing;
  the watcher's alarm for a store's thread that ended without `stop()`, and each store thread's alarm for an ended
  watcher; the alarm for a refused charge, read before the database; bounds on `interval_s` and `max_backoff_s`.
- services/gateway/README.md: the release retry's count, the trace notes, ending a release by hand, the settle order,
  the alarm lines and cover list, the bounds, the ways back from 0007 and 0008, upgrade 0008 to 0009, set-up list.
- docs/decisions/ADR-0138: the one sentence of decision 4 on the three sweeps.
- Tests: test_plt_011_postgres_before_switch_on.py (new, PostgreSQL); test_plt_011_housekeeper.py (bounds, ended
  threads, refused alarm; the fast thread tests patch the lower bound); two tests in
  test_plt_011_postgres_late_release.py follow the new count.

## Decisions
- No new function for the gateway's login and no signature changed, so gateways of version 8 and 9 both work on a
  database of either version (run, not assumed).
- The blank test is by code point (control characters, Unicode white space, default-ignorable characters, the Hangul
  fillers, the braille blank), not by a character class, so it does not depend on the database's locale and Arabic text passes.
- A refused charge is named by the alarm at once; what a person then does with it is unchanged (README).

## Checks
See the pull request text for the commands and counts of the final run.

## Tokens or cost
Unknown.

## Review round 1 (first full read of the pull request)
- 0009 also replaces `claim_owed` (same signature, owner, rights and search_path): it takes its rows once and returns
  at most the number asked for.
- The sweep tries kept releases by turn: those never tried first, then the one tried longest ago. A failed write with
  a code of a database that is out or takes no writes counts when another write of the same sweep went through. The
  sweep that goes on starts the count again before its call, so also when that call fails. The held-back line names
  the first release whose write failed, its code and how many were never tried.
- The blank test also refuses the annotation and Egyptian format controls and a text made only of combining marks
  (the combining blocks, the Arabic and Hebrew marks) and blanks; letters with marks pass.
- Tests for the guards of the first read (each SQLSTATE class, the refused-charge alarm's order, filter and its own
  try, the settle order's tie-breaks, the owner of `looks_blank`, each blank range, the region check of
  `write_off_release`); each switched off once in a copy is caught. README: a release that keeps failing alone, the
  encoding 0009 needs, alarms repeat on every pass.

## Review round 2 (the other side's read and our fix-check)
- The held-back count is kept with each release again: a sweep adds one for each release whose own write failed in it
  while the database took writes; a release kept later starts at 0, one written down or dropped takes its count with
  it, and the sweep goes on only when it counted and every release still kept has three (then they start at 0). The
  database is asked before the kept releases are read, and sweeps that overlap in one process count a release once.
  README, ADR-0138 decision 4 and the docstrings say the same rule.
- 0009 no longer states the rights of `due_tenants`, so it keeps the rights it had before the file ran (run with and
  without the README's REVOKE, and with gateways of the 0006 and 0007 versions).
- The blank test lists every Hebrew and Arabic mark of Unicode 15.0 and says exactly which marks it covers; the marks
  of other scripts are not listed. Tests cover each end of every listed range and every Hebrew and Arabic mark;
  Hebrew, accented and CJK names pass.
- README: the trace has no end set yet; the settle step's order holds for the tenants whose replay went through in
  that pass.
