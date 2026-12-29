# Session log: bpl-090-review-round-1

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-090

## Summary
Repair round on PR #1143 after the partner's security review of head d8186cde (one high, one medium, seven low findings).

## What changed, by finding
- H1 (the required check was red): two test ids held an object address, so `pytest -n auto` collected different lists. Both have fixed ids. A test now fails when any id of these tests holds an address; it is red on the old ids also in a run without `-n`.
- M1 (an agent could approve): only a principal of kind `human` is a person for these guards. Any other kind gets MKG-002 for an approval, the answer of a role that may not approve.
- M1, the reads: `member_count`, `members`, `recipients` and `reach` ask the same and answer MKG-001, as for a segment that is not shared. Why: Q-672(a) says only `human` is a user, the review queue refuses a service token on its reads too, and the names behind a segment are personal data. It costs nothing today: the chat carries the person's own principal, a customer access token never carries `agent`, and the release of a send reads the frozen list itself, not through a guard.
- L1 (short deny-list): a name is refused by its parts (mail, phone, mobile, contact, recipient, token, session, auth, subscribe, tel, wa) and by its end (id, ref, link, url, uri, number, no). Ordinary names such as `valid_until`, `hotel_name`, `hourly_rate`, `author_name` and `number_of_guests` pass; each has a test.
- L2: `members` and `recipients` give the records back with `title` and `title_field` empty.
- L3: the refusal is raised after the `except` block, so no first error hangs on `__context__`. The helper of the tests checks this for every refusal of every test.
- L4: the path for our log keeps plain names only; any other key or id is given by its position.
- L5: tests for known names that nest and for `kind`.
- L6: refused now: `$name`, `@name@`, the four brace pairs that NFKC does not fold, and `[x]`, `<x>`, `<<x>>`, `__x__`, `||x||` when x is a name of the list, has a `_` in it or is a usual field (English or Arabic). Prices, addresses, handles, Arabic text and marked words such as `[New]` pass; each has a test.
- L6a, left as it is: a damaged list is refused whole, also for a branch viewer. Dropping the damaged entry would show a count that may be wrong without a word, because an entry with a broken owner or place cannot be judged. The refusal names no record and no number. Written in the README.
- README: seven conditions on the caller (BPL-059). That row is the partner's, so docs/PLAN.md is unchanged.

## Own security review of the change
Result: no open defect found by the author; the partner's re-review decides.
- Kind: 13 values (agent, service, empty, None, unknown, other case, a list, a dict, True) on all five guards. For an approval also with a full, short, empty, missing and doubled list: one answer, the same code, text and `where` as for an outsider.
- Every change was looked at for a way to open something: the four guards only refuse more than before, apart from the emptied title.
- The new rules were run over all 88,114 texts of the JSON files in the repo. Outside schemas, test data and rich-text tags they refuse only the engine's four mail catalogues, which do write `$brand_name`. That code fills `$name`, so the README says that marketing content does not go through it.
- Long inputs made to slow a pattern down (up to 200,000 signs) take under half a second each.
- 67 single changes to the new conditions on a copy: tests go red for every one. The first run left three without a test (the shared word list, `telegram`, a closing double bracket); they have one now.
- Left: `[ghost]` and `«name»` read like ordinary text and are not seen, and neither is a sign right after a Latin letter (`Hi$name`, `Hi[first name]`), because prices and links have that. Safe only with a renderer that fills `{{name}}` alone, condition 6 of the README. A key of the content that is a plain word goes into our log as it is.

## Files touched
- services/blueprint/marketing_guards/: guards, placeholder check, refusals, README
- services/blueprint/tests/marketing_guards/: 914 tests, 285 of them new

## Decisions
- None new. Q-431 and Q-672(a) are applied as answered.

## Tokens or cost
Unknown.

## Next step
- Partner: re-review of the new head.
- BPL-059 (partner): the seven conditions in the README.
- #1011 (OPR-004): whichever merges second adapts `_seen`; the four points are in the PR text.
- A native speaker reads the Arabic texts.
