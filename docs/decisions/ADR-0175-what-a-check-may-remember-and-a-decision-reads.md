# ADR-0175: What a check may remember, and what a decision always reads

Status: Proposed
Owner: eldon
Approved by: both founders, for what the words below name (Tier 3): item 1, item 2 for the approval of a plan, and items 3 and 4. Open: the rest of
item 2 (ask for changes, reject, and the approvals inside the practice company), which no question named. A yes to these points is no read of a pull
request and no approval of one.

> Eldon, 2026-12-26, about 23:13Z, asked "Do these ten points stand as recommended?", answered "Yes to all 10" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106020849)). Row 4 of the
> table he was shown: "The practice company may remember that a document has already passed its check. Approving a plan always checks everything
> again." What it means: "Faster when ten judges are in it at once."

> The partner, 2026-12-28, 19:12Z, typed in chat: "A as recommended for all the opened cards" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8161380391)). What A was on the card "ADR-0175":
> "The practice company may remember that a document passed its check; approving a plan always checks everything again".

> Items 3 and 4. Eldon, 2026-12-29, by button, to a list whose row 5 was "#1093: ADR-0175 items 3 and 4": "Yes, recommended for all five
> (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8199689398)). The partner, 2026-12-29, about 20:30Z, typed in chat: "A for all"; the
> card "says that the yes also covers ADR-0175 item 3 (a page shows the approval as last read) and item 4 (approvals go ahead of new practice
> companies for up to 8 seconds)" ([#1093](https://github.com/EldonsLogic/Orrery/pull/1093#pullrequestreview-6550946771)).

## Context
Ten judges may open the online demo ([ADR-0141](ADR-0141-online-judge-demo.md)) at one moment, and the service works out one
thing at a time. A load run on slower machines showed that one judge needed too much of that time: one company read the same
plan, what was compiled from it and the parts library against the same schemas up to seven times, and every page worked out
the state of the approval from its record again. #1093 (WEB-062) removes the repeats. It touches the contract validator and
the approval, so it needs a record; the review of #1093 (2026-12-25, M1) asked for one.

## Decision
1. **What a contract schema has accepted may be remembered** (`services/blueprint/validator/accepted.py`).
   - Kept is a SHA-256 digest over the name of the schema and the whole document, with the type of every value. No document,
     no word of one, and nothing about who sent it.
   - A document that was refused is never kept, so an error is always the schema's own.
   - It is one memory for the whole process, of at most 500 digests, and it ends with the process. The contract schemas are
     read once per process, so a changed schema meets an empty memory.
   - It is asked only inside `remembered()`, in that thread. Today one caller does that: the practice company's build and the
     approval of items in it (`services/studio/practice`). Every other caller reads the document as before.
   - It replaces the schema's reading only. The validator's other rules, the compiler's rules and the gate run each time.
2. **The decision on a plan reads everything itself.** Approve, ask for changes and reject make the plan from the answers
   once more, work out its digest and read the record of approvals. An approval also reads the whole plan against the schema
   and the rules; it adds to the memory and takes nothing from it (`remembered(read=False)`).
   An approval of items in the practice company works out the plan's digest anew and compares it with the one the judge
   approved. The build behind it may use the memory of item 1.
3. **A page shows the approval as it was last read.** The state is read once and kept until the next decision
   (`services/studio/decide.py`). Only a decision adds to the record, under the lock that readers take too. After a decision,
   however it ended, the state is forgotten.
4. **Approvals go before companies.** A practice company that is made ahead lets the approvals of other judges go first, for
   at most 8 seconds, counted from when it joined the line. Companies are made in the order of the approvals, first for judges who already
   asked for theirs. This line knows ids of spaces and times, and nothing else.

Why it is safe: the memory answers one question, whether this schema accepted exactly this content. The answer is the same for
everybody and does not change while the process runs. Another plan, a changed value or a changed type is another digest and is
read. So a judge's plan can never be answered by somebody else's, only by the same content. From the time an answer takes, a
judge could at most tell that exactly the document they hold was accepted before.

## Alternatives rejected
- Remember the finished practice company by the content of its plan: it would hold what a judge told us beyond their own space.
  All judges of the load run tell the same story, so it would also have made the run look faster than real judges find it.
- Let a decision use the memory too: it would save a fraction of a second at the one place where a mistake counts most.
- Take out the repeated checks: each step would then trust the one before it. They stay, and only the reading is shared.
- Keep the memory on disk or share it between processes: it would outlive the code and the schemas it was made with.
- Longer waiting limits: a slow page would only be waited for longer.

## Consequences
- Less work for each judge on the same machine, with the same answers. The image job lets ten judges go the whole way on each
  pull request that touches the demo.
- Each rule above has a test that goes red without it: `services/blueprint/tests/test_accepted.py`,
  `services/studio/tests/test_apphost_decide.py`, `test_online_limits.py` and `test_online_practice.py`.
- Whoever adds a check that depends on more than the schema and the document (the time, the person, a setting) keeps it out of
  this memory.

What this record does not decide:
- whether the product's own build, on the real engine, may use the memory. Its adapter reads for itself; a change needs a
  record of its own;
- the limits of ADR-0141, how many judges the demo is for, or whether it goes online;
- that e-invoicing stays off without a VAT number (#1091).

## Supersedes
None. It adds to ADR-0141.
