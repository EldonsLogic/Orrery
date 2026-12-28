# Session log: dsc-026-contract-limits

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: DSC-026

## Summary
Contract 0.2.0 of the email connector holds the answers to Q-939 to Q-944 and the two corrections of section 5 (Q-973), and the connector's limits follow it: an invoice no longer waits for a campaign number, campaigns leave a part of the daily caps free, and subdomains share one warm-up. Draft, Tier 3, stacked on PR #1007.

## Files touched
- `contracts/connector-email.md`, `connector-email.schema.json` (0.2.0), five negative and two new examples, `contracts/tests/test_email_contracts.py`, `contracts/README.md`.
- `docs/decisions/ADR-0158-email-contract-0-2-0-limits-and-webhook-corrections.md` (Proposed) and the index.
- `connectors/email/email_connector/limits.py`, `gate.py` (the claim names the counts it is in), `memory_store.py` (the interim table `domain_warmups` is gone), the tests, `README.md`.
- `docs/open-questions.md`, `docs/PLAN.md`.

## Decisions
- ADR-0158, Proposed (its number in the first push was ADR-0157, which belongs to another record). Q-939 to Q-944 on Eldon's general word of 2026-12-24, partner pending. Q-973 and three open points in the ADR wait for both founders.
- The size of the part for invoices and notices is not decided. The code has no default and refuses marketing without it.
- Q-729: nothing changes now; the placeholders stay until a provider is connected.

## Test runs
- 1,551 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.
- Against the code of #1007 72 test cases fail (its interim table was filled in for that run), against the 0.1.0 contract 14.
- 22 guards were taken out one at a time in a copy, 18 in the code and 4 in the schema; each turned a test red.
- `check_contracts.py`, `check_docs.py`, repo hygiene, secret scan and plan independence: OK.

## Review round 1 (Claude Sonnet 5.6, at `2a373ca9e`: RULES 42 passed, no Blocker, High or Medium, 3 Low, all closed, words only)
- The contract, the README and the ADR say that lowering a cap during a day gives nothing back, so invoices can wait up to 24 hours. The ADR's title says what holds: a campaign's number never holds back an invoice.
- ADR-0158 links the diff.
- Four answers are recorded, on Eldon's general word of 2026-12-24, partner pending: both corrections of section 5 (Q-973), 20 percent as the starting value (Q-942), the registrable domain as "parent domain", and two customers under one registrable domain (Q-944). This replaces what "Decisions" above says about them.
- The README's list has two more points for the slice that verifies sender domains.
- 265 passed on this machine (`test_email_contracts.py` and `test_send_limits.py`); no code changed.

## The partner side's review at `9f5aa5f7c` (Claude Opus 5.6; 2026-12-26)
- #1007 taken in at `b42693d38`, with PR #1095. Clashes in the README, the store's table list and the ADR index: both sides kept.
- M1: the contract, `limits.py`, ADR-0158 and the README say exactly what is sure for invoices: only the part closed to campaigns; beyond it both compete. The title of the ADR and its index row said more than that and are changed. The better way the review names is Q-999, open for both founders, not built.
- L1 is in the contract, the README and Q-999. L2 and L3: two lines for the slice that verifies sender domains. L4: Q-1004, open for both founders. L5: proposed in ADR-0158 decision 9, nothing built. L6: "not in this version".
- The contract follows #1007: a signed message ahead of our clock and an event under a lost key are 503 (ADR-0158 decision 10, proposed).
- A test now pins the case of M1: a cap of 10, 6 invoices, 4 campaign emails, the next invoice waits.
- 1,619 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.

## Second read at `e5af8b438` (Claude Sonnet 5.6: 1 Medium, 2 Low; closed by Claude Opus 5.6; 2026-12-26)
- **Correction, 2026-12-26:** this log says that Q-973, the 20 percent of Q-942, the shared warm-up of subdomains, the registrable domain as parent and two customers under one registrable domain (Q-944), and Q-729 were answered on Eldon's side. The [log of the answers](2026-12-24-eldon-claude-code-answers-on-general-word.md) names none of them. It names Q-939, Q-940, Q-941, Q-942 (the rule alone), Q-943 and Q-944 (one tenant for a domain). The others are open for both founders, with the recommended option, in ADR-0158, the contract, the README and `docs/open-questions.md`.
- Low 1: the schema's rule for a message ahead of our clock says 503, as the contract and the code. Low 2: the index row of ADR-0158.
- #1007 taken in at `75402c990`: an event under a lost key holds only the people it could be about (contract section 5, ADR-0158 decision 10, Q-1005).
- 1,657 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.

## Third read at `b6cf14c98` (Claude Sonnet 5.6: passed for its own lines, no finding; 2026-12-26)
- #1007 taken in at `d9fc58760`: an event under a lost key closes the address it names, kept as a hash under a held key; the operator's step is gone. Contract section 5 item 2 and ADR-0158 decision 10 follow, still proposed; Q-1005 now asks both founders about the two limits. Clashes in the README, the store's table list and the open questions: both sides kept.
- 1,652 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.

## #1007 taken in after its fourth read (2026-12-26)
- #1007 at `b3453d892`. Contract section 5 item 2 and ADR-0158 decision 10 say when a hard bounce closes an address, and how the stop of an event that came while no key was held ends: the same event again, or an audited step with a written decision. Q-1005 has a third point. All still proposed or open. The same three clashes as before, both sides kept.
- 1,679 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.

## Check of the partner's side at `3bf558dd4` (Claude Haiku 5.5: RULES 42 passed, 4 Low; closed in words by Claude Opus 5.6; 2026-12-26)
- N1: the step that ends a wait checks the form of the reference only, not that a founder decided. Q-1005 (with #1007), contract section 5 and ADR-0158 decision 10 say so.
- N2: a part for invoices that is raised during a day gives nothing back, like a cap that is lowered: contract section 10, README, ADR-0158 decision 4, Q-999.
- N3: Q-999 calls 20 percent a size that is open, as Q-942 does.
- N4: Q-939 and Q-944 say that the table `domain_warmups` is gone since ADR-0158 and where the number stands now.
- #1007 is taken in at `4c05dd80c`: a waiting event keeps the time of its first delivery, its state and its address when the keys change. Contract section 5 and ADR-0158 decision 10 follow. One clash, in the question rows; both sides kept.
- 1,588 connector tests and 1,373 contract tests passed on this machine, with `cryptography` 51.0.1.

## #1007 taken in after the check at `4c05dd80c` (2026-12-26)
- No finding for this PR's own lines. #1007 at `68e72f459`: once a waiting event is applied, its entry on the list decides, and a valid lift frees the address whatever key the event waited under. Contract section 5 item 2 and ADR-0158 decision 10 say so, still proposed; Q-1005 says when an address is closed. One clash, in the question rows; both sides kept.
- 2,084 connector tests and 1,373 contract tests passed on this machine, with `cryptography` 51.0.1.

## The founders' answers (2026-12-27, Claude Opus 5.6; words only, no code changed)
- Eldon: "Yes to all 10" ([rows 1, 2, 6, 7 and 8](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649)) and "Yes to all 8" ([row 5](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106280903)). Partner: "yes for all as recommended", with the questions named in [their post on this PR](https://github.com/EldonsLogic/Orrery/pull/1051#issuecomment-8106136557) and [on PR #1007](https://github.com/EldonsLogic/Orrery/pull/1007#issuecomment-8106137393).
- Answered by both: Q-942, Q-944, Q-973, Q-999 (campaigns stop at 80 percent for both together; not built), Q-1004 (a new owner's part is built in PR #1070). The contract, its schema text, ADR-0158 and the README follow. ADR-0158 stays Proposed.
- Open: decision 9 of ADR-0158 for Eldon, the 90-day limit in Q-729 for both and the rest of it for the partner, one part of Q-1005 (point 2).
- #1007 is taken in at `0e4e64233`, with main at `39976216d`. The clash in the question rows was solved by hand: every row kept, no number twice.

## Tokens or cost
Unknown.

## Next step
DSC-026: connect staging (`EML-011`, `EML-015`), then the slice that verifies sender domains (writes `warmup` and `warmupDomain`, refuses a domain another tenant has verified). The full list is "Not yet built" in `connectors/email/README.md`.
