# Model routing

Status: accepted
Owner: eldon

Choose the cheapest tier that can do the job reliably. Model names change; tiers do not. Current models per tier: [model-registry.md](model-registry.md). Costs are UNVERIFIED.

## Tiers
| Tier | Use for | Examples |
|---|---|---|
| Strongest | Architecture, ADRs, contracts, security review, accounting and tax logic, planning, hard debugging, anything touching the ledger or compliance | Blueprint schema, tenancy design, ZATCA component review |
| Mid | Implementation of a scoped task with clear acceptance criteria | A validator, an API endpoint, a screen |
| Small | Boilerplate, tests from a spec, docs, search, formatting, summaries, translation drafts | Fixtures, README updates, link fixes |

## Rules
- Review uses a different model (ideally a different vendor) than the author. Security and compliance reviews use Strongest.
- Escalate one tier when a task fails twice. De-escalate when a task is purely mechanical.
- Deterministic logic (ledger, tax, e-invoice, payroll maths) is written and reviewed at Strongest and tested with property tests; never delegated below Mid.
- Arabic text: Strongest or Mid drafts, an Arabic-speaking human approves anything user-facing or legal.

## Default tier per subagent role
The orchestrator runs at Strongest and owns the plan row, the briefs, git, the session log and the final check. Subagents start at these tiers unless the task touches a Strongest-only area above:
| Role | Does | Tier |
|---|---|---|
| Explorer | Reads code and indexes, returns file paths and facts; edits nothing | Small |
| Researcher | Reads external sources, writes findings with URLs and access dates to `docs/research/` | Mid |
| Worker | Edits the allowed paths in its brief and runs their checks | Mid |

## Advisor checkpoints (standing rule, GOV-083)
An advisor is a model of the orchestrator's tier run one effort level higher (for example Opus as advisor to an Opus orchestrator). It reads and comments but never edits files or runs git. Use Fable as advisor only where Eldon's cost rule allows Fable (the first review of a Tier 3 tax, ledger or security PR). Skip the advisor on Tier 1 work. The number of calls is capped by task type:
| Task type | Calls |
|---|---|
| Normal task | One, **before done**: before `scripts/finish_session.py` and the PR, what is missing (a test, a log entry, a rule)? |
| Security, tax, ledger or compliance work, and reviews of them | Two: one **before committing to an approach** (before the first code edit, ADR draft or review verdict: is the approach right and is anything already decided elsewhere?) and one **before done** |
| Any task, extra call | When the same fix has failed twice (the escalation rule above) or correctness is in doubt: is the work in the wrong place, and should it stop rather than retry? One call per event, on any tier including Tier 1. Say why in the log |

The rate is reviewed at each token check-in: the partner's periodic review of token use (`measure.py` in the coordinator-ops setup), recorded in that session's log. A step is one model turn. Aim: 2 advisor calls per 100 steps or fewer, with no quality loss; if the rate is higher, the check-in records why or lowers the caps by a PR to this file.

Give the advisor the brief, the diff and the error, not the whole transcript. The advisor does not replace the cross-model PR review: a same-vendor advisor is a self-check, and the PR is still reviewed with a different model (AGENTS.md). Record each advisor call, what it caught and its token cost (or "unknown") in the session log.

## Orchestrator rules
1. Break work into small scoped tasks, each with a plan ID, goal, files in scope and acceptance criteria. Never hand out "build X".
2. Run research and independent files in parallel subagents; do not parallelise edits to the same file.
3. Cap context: give a subagent the role file, the task and the few files it needs. Read indexes (INDEX.md, STATUS.md, PLAN.md rows), not whole folders.
4. Keep files under about 500 lines; split if larger.
5. Subagents write findings to files with sources; they return short reports.
6. Do not use worktree isolation unless two agents must edit the same files; clean up worktrees after merging.
7. The orchestrator never commits or pushes unless the session task says so, and always ends the session with a log file.
8. Anything an agent cannot verify is labelled UNVERIFIED.
