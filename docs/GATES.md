# Readiness gates

Status: accepted
Owner: eldon

Current gate: G0

Gates replace dates. Work for a later gate may start early, but nothing counts as passed until every exit criterion below is met and written down. Plan rows carry their gate in [PLAN.md](PLAN.md).

**Changing the current gate** needs both founders in writing (a PR comment from each, or a signed line in the log) and an ADR in [decisions/](decisions/INDEX.md) that lists the evidence for each criterion. Then edit the `Current gate:` line above in the same PR.

## Phase and gate exit check
Every gate, and every delivery phase described in [architecture/](architecture/), closes only after a recorded exit run (RULES 48). Nothing from the next stage counts as passed before that.
1. Run `python3 scripts/phase_exit_check.py --phase <name>` (`--list` shows the names). It runs the repo checks, the lane guard and the test suites that exist, checks that the plan rows are `done` (for a gate, every plan row in that gate, except market-release rows whose markets are excluded, see below), and reads the evidence list in `docs/specs/phase-exit-criteria.json`, which has an entry for each gate G0 to G5 (transcribed from this file; this file wins) and for the delivery phases. `--skip-run` is a dry run and never closes anything.
2. Record the run in a session log whose header has the line `Phase exit: <name>`, one line `- <evidence-id>: PASS <note or link>` per evidence item, and `Reviewed by: <name> (<model>)`.
3. The reviewer line must name the other founder or a different model than the log's author; the other founder's review of the pull request is the real control, since a log is only a record. A failed item keeps the phase open; fix it and run again.
4. Closing a gate also needs the founders' written agreement and an ADR, as above.

## Market release (ADR-0076, GOV-088)
Saudi Arabia and the UAE are phase-one markets, one notch behind Egypt and Qatar, and excluded from the sold scope until their release passes (ADR-0076 item 2). Their rows keep a gate as a work target but do not block it:
- A plan row whose Item ends `Market release: SA`, `Market release: AE` or `Market release: SA, AE` is a market-release row. It does not block its gate's exit when every market it names is listed under `excluded_markets` in `docs/specs/phase-exit-criteria.json` with the ADR that excludes it in writing. A row that also serves Egypt or Qatar is split, never tagged.
- A gate row may not depend on a market-release row; the exit check reports it.
- Each excluded market has a release entry, `SA-release` and `AE-release`, closed with the same exit run: every row tagged with that market done, its evidence below recorded as PASS, and the founders' written agreement with an ADR that removes the market from `excluded_markets`.
- Adding or removing a market in `excluded_markets` is a criteria change (RULES 48): both founders in writing.
- An exclusion counts only while the ADR it cites has `Status: Accepted` and one header line `Excluded markets: <codes>` (for example `Excluded markets: SA, AE`) that lists the market, so the decision itself records the exclusion; with a Proposed, superseded or missing ADR, or no such line, the market's rows block their gates again. An HTML comment in that ADR's header voids the exclusion. A test pins the exact set of tagged plan rows.
- The exit check also reads the record of excluded markets, `docs/specs/excluded-markets-record.json` (GOV-088). It needs exactly one entry per market in `excluded_markets` and none for any other market. Each entry has the ADR the criteria cite, the approver `eldon, partner` and the hash that `python3 scripts/phase_exit_check.py --exclusion-hash` prints (sha256 of `excluded_markets` as canonical JSON). The cited ADR's header (before any heading after the title) must also hold two lines, each once, outside code fences and comments, at the start of the line, each in a paragraph of plain text that holds only record lines (they may share one), with blank lines around it: `Excluded markets approved by: eldon, partner` and `Excluded markets hash: sha256:<hex>` with the same hash. An ADR header paragraph that holds anything besides record lines, such as a line with backticks, cannot take them. Any mismatch (a missing or malformed record, a missing or extra entry, another ADR, a missing approver line, a hash that differs, or a criteria edit after the hash was recorded) fails `--phase` and drops every exclusion, so every market-release row blocks its gate again. Until the founders record the hash and the approver line, every `--phase` run fails on this check.
- Limits of that check, stated plainly: it proves the record, the criteria and the ADR agree, not that the founders accepted them. One PR that adds an ADR marked Accepted, edits the criteria and fills the record passes it, and `--tag-guard` likewise trusts an ADR added in the same PR. The control is the other founder's review of that PR; the `main` ruleset currently requires no approving review, CODEOWNERS is not enforced and `python-tests` is not a required check. Requiring review on `main`, or a guard that the cited ADR is already Accepted at the merge base, is a founder decision. The check reads the criteria, the record and the ADRs from the working tree, as it reads the criteria and the plan, so run an exit on a clean checkout of the commit being recorded.
- The tag counts only at the very end of the Item, with whole market codes; any other `Market release:` text in an Item is reported as malformed and the row keeps blocking. Adding, removing or changing a tag needs a line `Market tag change: <ID>[, <ID> ...] (ADR-nnnn)` in a session log added in the same PR (not inside a code fence or comment), citing an ADR in `docs/decisions` that is `Status: Accepted` and states the row's resulting tag on a line `Market tag: <ID>[, <ID> ...] -> <SA[, AE] | none>` at the start of the line with no indentation, outside code, comments and raw HTML blocks (`script`, `style`, `template`, `textarea`, `title`, `pre`, `code`, `xmp`, `listing`, `plaintext`, `<?`, CDATA; a record counts only in standalone Markdown text), the cited ADR number resolving to exactly one readable file that is `Status: Accepted` with every `Status:` line saying Accepted (two files under one number, or an unreadable one, refuse the citation), and one consistent stated tag for the row (naming the row or the market elsewhere is not enough); both record lines must sit in a paragraph of plain text (blank lines around it, no `[`, `]`, `$`, `|`, backtick, `<` or `!` in it, no line starting with `>` or indented by a tab or 4 spaces), the cited ADR's status line must start at column 0 (no space, tab, `>`, `-` or `* ` before it) and may not have `[` or `$` on it or above it in its paragraph, and a log holding a record, or a cited ADR, that holds a footnote (`[^`) or display math (`$$`) is refused, because a record there may be in a link title, footnote, table cell or math the reader never sees; a tagged row whose Item text changes, or an untagged row that is deleted, needs the same line; `python3 scripts/phase_exit_check.py --tag-guard` checks this against the merge base with `origin/main`, reading only committed files at HEAD (`--draft` checks the working tree and never passes) (GOV-092). The real control is at PR time: the CI `pr-log-gate` job runs the guard on every pull request (an exit run on main compares main with itself and proves nothing). These refusals are a bounded denylist of the shapes where the line scanner and GitHub's renderer were found to disagree, not a proof that no other shape hides a line; no further container shapes are added under GOV-092. The stronger design (a strict column-0 full-line rule, or the record kept in a structured file like `excluded_markets`) is a recommendation for the next GOV row, in the 2026-12-09 GOV-092 gap F session log.

SA-release evidence:
- Every plan row tagged `Market release: SA` (alone or with another market) is done.
- A ZATCA Phase 2 invoice passes the ZATCA sandbox (signing, hash chain, clearance and reporting) (CMP-004).
- Counsel has answered in writing whether vendor certification is needed to sell ZATCA-compliant software (LEG-007).
- E-invoicing and payroll for Saudi Arabia (ZATCA, Mudad and WPS, GOSI) shipped (CMP-007, CMP-008, CMP-016, which carries the Saudi payroll files and module), as G3 asks per sold market.
- The founders agree in writing, with an ADR, to remove SA from `excluded_markets` and add Saudi Arabia to the sold scope.

AE-release evidence:
- Every plan row tagged `Market release: AE` (alone or with another market) is done.
- E-invoicing and payroll for the UAE (UAE e-invoicing through the chosen provider, WPS) shipped (CMP-011, CMP-012, CMP-014, which carries the UAE payroll files and module), as G3 asks per sold market.
- The CMP-017 PDPL programme review covers UAE federal data protection law (PDPL UAE) and is recorded as done for the UAE (records of processing, consent, subject requests, DPO decision).
- The founders agree in writing, with an ADR, to remove AE from `excluded_markets` and add the UAE to the sold scope.

## G0 Foundation
- Private org repo with branch protection, CI green, pre-commit installed on both machines.
- Rules, roles and logs in place (AGENTS.md, agents/, docs/log, docs/PLAN.md).
- Change-engine security fixes CE-SEC-001 to CE-SEC-004 done; no known open security bug in code that touches a real site.
- Founders' agreement signed, including IP assignment of the prototype.
- ADRs accepted by both founders: tenancy (0006), identity (0007), Blueprint contract (0003).

## G1 Spine proven
- A hand-written Blueprint compiles to a fresh tenant, applies and diffs, and a failed or unwanted apply is recoverable (ADR-0028), on a real bench.
- Compliance for the first pilot market is proven in its own sandbox or checklist. For Saudi Arabia that is a ZATCA Phase 2 invoice passing the ZATCA sandbox, evidence SA-release-1, which does not block a pilot in another market (ADR-0026, ADR-0076).
- Arabic bilingual tax invoice PDF reviewed by an Arabic-speaking accountant.
- Tenant creation is one scripted command; the 50-tenant spike has a written result.
- The GPL boundary for SaaS-only delivery is answered in writing by [gpl-saas-boundary.md](research/gpl-saas-boundary.md) and by counsel's written answer on [ADR-0074](decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md) uncertainties 3 to 6, and its compliance rules are enforced as ADR-0074 defines; counsel has answered the vendor-certification questions in writing for each market in the sold scope (the ZATCA question, LEG-007, is evidence SA-release-2).
- Arabic eval set v0 and the model bake-off are done; a model tier list exists.

## G2 Pilot-ready
- One real business goes from discovery to a Blueprint (simulated month optional) to live, with the human review gate and the one chat.
- Role-based views work for at least owner, accountant and sales roles.
- Tenant branding works end to end with guardrails (ADR-0014).
- Customer contract with the anonymised-reuse clause is signed for Pilot A.
- Eval thresholds are enforced in CI as a release gate.

## G3 Paying-customer-ready
- Security baseline checklist met; independent penetration test done and findings fixed or accepted in writing.
- Backups tested with timed restore drills; export and delete work and are verified.
- Billing, terms, privacy policy and DPA live; support process and status page running.
- Per sold market: e-invoicing and payroll (for example UAE e-invoicing, WPS, GOSI) either shipped or explicitly excluded from the sold scope.

## G4 Repeatable
- Autonomy and reuse targets in [strategy/08](strategy/08-product-vs-software-house.md) met across several clients.
- Services share of revenue and setup margin on or above the table for the client count reached.
- Second vertical template and second market assessed with evidence.

## G5 Scale
- Self-serve signup with plan gating switched on.
- Second market live (the market chosen in GTM-015; if it is Saudi Arabia or the UAE, its release evidence, SA-release or AE-release, is recorded as PASS first); certifications chosen and in progress.
- Hosting capacity plan proven at volume; custom domains available.
