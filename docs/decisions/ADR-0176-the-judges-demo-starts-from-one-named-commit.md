# ADR-0176: The judges' demo is deployed from one named commit of the demo branch that both sides have read

Status: Accepted
Owner: eldon
Approved by: both founders on 2026-12-26, each typed in chat and posted on #1087. Eldon: "Yes, agreed" ([posted 11:45:49Z](https://github.com/EldonsLogic/Orrery/pull/1087#issuecomment-8092166702)), in answer to "Do you agree that the demo may go online from one named, fully read version of the demo branch?". The partner: "A" ([posted 12:00:44Z](https://github.com/EldonsLogic/Orrery/pull/1087#issuecomment-8092428972)), where A was "yes. It's what you already agreed to, and nobody can slip in an unchecked version.", on a card that said "The demo starts only from one exact version that both sides have checked for security, with no serious problem open. Every later version goes through the same check." Limits that both comments state: each yes covers the decision as worded in the question, and neither founder read the text of this record. Neither yes is an approval or a read of pull request #1087, a word to merge it, or the word to go online

Plan ID: WEB-062.

## Context
[ADR-0141](ADR-0141-online-judge-demo.md) item 10 says that the judges' demo is deployed by hand from reviewed code on `main`. The demo consists of 17 parts, each its own pull request with its own review. They are collected on the demo branch `web-062-online-service`, and `main` may not hold all of them in time.

On [#950](https://github.com/EldonsLogic/Orrery/pull/950) the question was put whether the demo may start from the demo branch in that case. The partner's side answered on 2026-12-26 that it may, under conditions, and asked for the text of ADR-0141 item 10 to follow. It installs only the one commit that is named to it. A branch moves with every merge, so "code of the demo branch" alone would let code onto the server that nobody has read.

## Decision
In ADR-0141 item 10 the words "deployed by hand from reviewed code on `main`" are replaced by this:

1. The demo is deployed by hand from **one named commit** of the demo branch `web-062-online-service`. The name is the full 40 characters, written on #950.
2. Both sides have read exactly that commit for security, each with a different model, and no Blocker or High is open. An unread commit is never deployed. An earlier or a later commit of the same branch is an unread one until it is named and read too.
3. The package for the server is made only when the newest commit of the demo branch is the named one. The check is an exact comparison, and when it fails, no package is made (runbook, B6).
4. A new version of the demo follows the same steps with a new named commit.

This allows the installation on the demo's own server for our own tests. Judges come only when the partner's side has read all 17 parts with no Blocker or High open, the cap on the traffic is tested, and Eldon has said the word on the day.

Every part still goes to `main` through its own review. The rest of item 10 (one small container in Frankfurt, made-up data, the secret store) and the rest of ADR-0141 stand.

## Alternatives rejected
- Wait until `main` holds all parts: the demo might not be ready in time, and the review of each part would be under pressure from a date.
- Any commit of the demo branch: whoever merges into the branch would decide what runs on the server, without a second read.
- A tag on the branch: a tag can be moved to another commit, a full commit name cannot.

## Consequences
- Until both founders have accepted this record, ADR-0141 item 10 holds as it stands and nothing is installed from the demo branch.
- The server's files (`services/studio/host/`, #1087) must be merged into the demo branch before a commit is named, because the named commit has to hold them.
- Nothing is merged into the demo branch between the naming and the package. Otherwise the check stops and the new commit has to be read and named.
- A fix found late costs one more read of the difference by both sides (WEB-062).

## Supersedes
[ADR-0141](ADR-0141-online-judge-demo.md) item 10, the words "deployed by hand from reviewed code on `main`" only. The rest of ADR-0141 stands. Effective once this ADR is Accepted.
