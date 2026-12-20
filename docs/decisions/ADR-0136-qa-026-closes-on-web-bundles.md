# ADR-0136: QA-026 closes on the web bundles; mobile and desktop apps are guarded by an absence check

Status: Accepted
Owner: eldon
Approved by: Eldon's decision of 2026-12-19 (narrow QA-026 to the web bundles and mark it done). And the partner (sayegh9), 2026-12-20, verbatim "2. A" (approve ADR-0136), given in the partner's session and relayed on PR #879 by the partner's coordinator. Accepted on merge.

## Context
[ADR-0074](ADR-0074-gpl-boundary-research-and-narrow-counsel.md) decision 3c lets a rule whose surface does not exist count as enforced through a check that asserts the surface is absent, and keeps the rule's plan row open until the surface exists and is checked. QA-026 (rule 2) covers web, mobile and desktop bundles. The web bundles are checked by the required `web` job. [ADR-0022](ADR-0022-web-stack.md) says a native mobile app is not needed before G3; it does not name desktop apps, and Eldon's decision of 2026-12-19 treats both as G3 or later. So under 3c a G1 row would stay open until then.

## Decision
For rule 2 only:
1. QA-026 covers the shipped web bundles and is done.
2. `web/scripts/check-bundle-engine-gpl.mjs` keeps failing if it detects a mobile or desktop app, by a fixed list of config files and framework dependencies. It runs in the required `web` job.
3. Whoever adds such an app builds its bundle in CI, scans it for rule 2 and replaces that assertion in the same PR. Rule 2 applies to that bundle unchanged.

## Alternatives rejected
- Keep QA-026 open until an app exists: a G1 row would wait on G3 or later work.
- A new row for the app bundles: the failing check already forces the work when an app appears.

## Consequences
- The G1 exit log links the evidence for rule 2 as before (ADR-0074 decision 3): the web check and the absence assertion.
- The detection list is a tripwire; an app built with a framework outside it would not be noticed, so the PR that adds any app extends the check.

## Supersedes
[ADR-0074](ADR-0074-gpl-boundary-research-and-narrow-counsel.md) decision 3c, the clause "the rule's plan row stays open until the surface exists and (a) holds", for rule 2 (QA-026) only. The rest of ADR-0074 stands. Effective once this ADR is Accepted.
