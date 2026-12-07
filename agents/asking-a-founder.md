# Asking a founder

Status: proposed (needs both founders' review)
Owner: partner
Plan: GOV-090

How any agent puts a decision to a founder, so the answer takes seconds and the choice is clear. It sits under [../AGENTS.md](../AGENTS.md) and [../docs/RULES.md](../docs/RULES.md); if a rule there is stricter, the rule wins. It changes no gate, lane or review rule.

## When to ask
- Ask only for a real founder decision: a conflict between two rules, an architecture or design trade-off, a Tier 3 review call, a destructive or external action (delete, send, pay, publish, change a permission), or a merge not already covered by RULES 10 or AGENTS.md. Force-push is never allowed (AGENTS.md), so it is never an option to offer.
- Everything else: act, state the assumption you made, and record it in the log. Do not ask "shall I continue?".
- A question that comes from two conflicting rules also goes into [../docs/open-questions.md](../docs/open-questions.md) (AGENTS.md: when two readings conflict, stop and add an entry).

## Who asks
- The main thread asks. Children and subagents never ask: they stop and report the question in their result (see [delegation-playbook.md](delegation-playbook.md)).
- Use the harness's structured question tool where there is one (for example `AskUserQuestion` in Claude Code). Where there is none, send one plain message with the same fields.

## The contract for one question
1. **One decision per question.** Exception: up to four low-risk review items (see [tier3-review-protocol.md](tier3-review-protocol.md)) may share one question.
2. **Plain and scannable in 15 seconds.** Say where (`path:start-end` and a permalink pinned to a commit on `EldonsLogic/Orrery`), what the code does, and why it matters. If a technical or domain term is needed, say its concrete effect in the same sentence.
3. **Two to four options.**
   - Option 1 is your recommendation, marked `(Recommended)`, so it is the one-click default.
   - Each option states the exact outcome if chosen.
   - An option that asks for a code change names the change in one sentence.
4. **Show the code.** At most 12 changed lines, middle truncated with `...`. If the question tool has a preview field, put the lines and the permalink there. If it does not, print them in the message just before the question.
5. **Cite the rule** that shapes the recommendation (RULES n, ADR-n, AGENTS.md section).

## Which option to recommend
Rank in this order and never recommend a shortcut that trades away a higher item:
1. **Security.** Fail closed, no caller-supplied roles or tenants, strict tenancy isolation, untrusted input validated (RULES 25, 26, 42).
2. **Correctness, compliance and longevity.** Deterministic ledger, tax, payroll and audit logic; numbers from code, never guessed; no hidden coupling or migration traps (RULES 21, 30; ADR-0031).
3. **Scalability.** Safe under load and tenant growth.
4. **Accessibility and usability.** WCAG 2.2 AA and a clear UX. Arabic and right-to-left are hard requirements from day one (RULES 32), never traded for a shortcut.

## Example (illustrative; the path is made up)
`src/ledger/post_entry.py:42-51`, permalink `https://github.com/EldonsLogic/Orrery/blob/<sha>/src/ledger/post_entry.py#L42-L51`

Question: "The ledger entry takes the tenant ID from the request body before the session. A caller could name another tenant and post to the wrong ledger (RULES 26, 42). How should we handle it?"
1. `(Recommended) Derive the tenant only from the verified session`: remove the body field, read the session value, return 403 if it is missing.
2. `Accept the body tenant only when it equals the session tenant`: compare both, return 403 on a mismatch, keep the payload shape.
