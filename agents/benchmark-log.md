# Agent benchmark log

Status: accepted
Owner: eldon

Append-only record for [benchmark.md](benchmark.md). One row per run; never edit a row, add a new one. Tokens and duration are as reported by the harness for the delegated run.

| Date | Task | Class | Model (tier) | Tokens | Duration | Outcome | Defects found by the orchestrator | Notes |
|---|---|---|---|---|---|---|---|---|
| 2026-11-16 | SEC-003 prompt-injection defence design (PR 66) | Design document | Fable 5.2 (strongest) | 126k | 4 min 46 s | accepted | 0 | 400 lines, 34 attack cases, 36 requirements; verified sources limited to three, the rest marked UNVERIFIED |
| 2026-11-16 | DAT-001 data classification and retention (PR 67) | Research with sources | Fable 5.2 (strongest) | 171k | 11 min 29 s | accepted | 0 | 37 statutory rows: 9 official text, 6 non-official text, 6 secondary, 16 UNVERIFIED; Qatar none verified; figures not re-verified by the orchestrator |
| 2026-11-17 | BPL-004 Blueprint compiler (PR 72) | Rigid or deterministic code | Opus (strongest) | 292k | 16 min 23 s | accepted | 1 | Found that the fake adapter was not on main (a process error upstream, not the agent's); 81 tests, golden file derived from the contract; six files vanished mid-run and were rewritten identically |
| 2026-11-17 | DAT-002 synthetic datasets (PR 76) | Mechanical implementation | Sonnet (mid) | 139k | 6 min 11 s | accepted | 0 | 105 tests, determinism four ways; scope kept; lane gap reported |
| 2026-11-17 | BRD-004 token layering resolver (PR 79) | Mechanical implementation | Sonnet (mid) | 156k | 9 min 1 s | rework | 1 | 262 tests passed alone but one test imported `conftest` by name and failed when all services were collected; fixed by the orchestrator |

Reading these five: one small defect in two of five runs, both caught by running the whole suite, not by the agent's own run. The cheapest useful check is to run every suite together before merging. Five runs are too few to compare models.

## Advisor checkpoint trial (GOV-083)
Rows for the advisor trial in [routing.md](routing.md) "Advisor checkpoints". Measured by the partner's coordinator with its `measure.py` script (outside the repo) over the partner's own Claude Code transcripts; weighted input-equivalents, model price differences ignored; Eldon's sessions are not covered. A step is one model turn. One row per check-in, appended; the review point before the G1 exit run adds its result as a row. Starting figures below are copied from the partner's check-in notes (outside the repo) and are not re-measured here; whether the rate counts all steps or only subagent steps is not stated for every row (UNVERIFIED).

| Check-in (UTC) | Window | Task-type labels | Advisor calls per 100 steps | Advisor share of cost | Quality guards | Notes |
|---|---|---|---|---|---|---|
| 2026-11-29 | Baseline before the coordinator's advisor use, 11,070 steps | No cap (the GOV-073 trial text was already in the repo, merged 2026-11-26 in #341) | 0.8 | 5% | - | The partner's coordinator-ops token baseline, not one of the GOV-038 rows above |
| 2026-12-03 | 2026-12-02 22:00 to 2026-12-03 13:00 | No cap | 3.8 | 22% | No rework reported | An earlier count of the same start (20 calls in 503 steps) gave 4.0 |
| 2026-12-05 | 2026-12-03 13:00 to 2026-12-05 08:05 | Cap; security or tax covered every review of security work | 3.6 | 22% | 0 duplicate posts in 157, no red CI, no rework reported | 21 of 46 typed subagents labelled security; normal 1.14 calls each, security 2.05 |
| 2026-12-05 17:38 | 2026-12-05 08:05 to 17:38 | Cap; labels as in routing.md now | 2.7 | 18% | Not recorded | Basis of the PR #553 figures |
| 2026-12-06 15:54 | Last 24 hours | Cap; labels as in routing.md now | 3.2 | 20% of subagent cost | 35 PRs with more than 2 review posts in 24 hours (rework guard, not analysed) | Above the aim of 2 |
| 2026-12-07 16:53 | Last 24 hours | Cap; labels as in routing.md now | 3.8 | Not recorded | Not recorded | Above the aim of 2 |
