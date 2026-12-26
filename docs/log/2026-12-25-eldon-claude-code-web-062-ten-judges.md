# Session log: web-062-ten-judges

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062


## Summary
WEB-062: ten judges at once get through the online demo with room to spare, in one room and at ten addresses. The work goes into #1093, with that pull request's own review points.

## Causes, measured
Two heads in one GitHub job, one after the other, twice, on three machines (run 51770254483): both took the same time on each machine. So the red run of the image job (51768006732) came from a slower machine, and it showed that the demo needed too much work for one core.
- A plan was checked against its schema up to seven times for one company; the parts library, too. Now once per build, by a digest of the content (`validator/accepted.py`). A decision reads the plan itself.
- The interview's answers copied the whole plan once per answer with `copy.deepcopy`: a third of all the work for one visitor (`apply_answers.py`).
- Every page worked out the state of the approval from the record again, two or three times per request: a quarter of the work (`decide.py`). Now it is read once between two decisions; a decision reads the record itself.
- A decision made the plan several times. Now once, for itself.
- Companies that are made ahead took the core from judges who were pressing "Approve". Now approvals go first, for at most 8 seconds.
- The first look was refused as busy while the judge's own company was being made, and came back later and later. Now the service knows whose company is on its way, serves those who asked in the order of their approvals, waits when it is nearly there, and says `"making": true` otherwise.

## Numbers
Ten judges, last company there after, before and after, same machine, same job (runs 51781980242 and 51784855454): Intel 8573C 18.6 to 21.0 s, now 10.1 to 13.3; EPYC 9V74 16.1 to 18.4, now 6.7 to 10.0; EPYC 9V45 9.5 to 14.9, now 5.0 to 5.2. Slowest approval of the plan: 4.0 to 13.1 s, now 1.1 to 4.2. The table in `services/studio/README.md` has fifteen and twenty.
The image job of 715a0af5d (run 51787533910) got an EPYC 7763, the slowest processor GitHub gave, one run each: ten in one room, last company after 11.5 s, slowest approval 2.8; ten at ten addresses, 14.6 and 3.4.
The merge of #1081 at e6a1e76b: 527 of 528 touched tests passed. The red one compared real time with a limit and failed on a busy machine (a company that takes 2 s turns it red every time); the rule now has a test with its own clock.

## Decisions
- Nothing is shared between judges. What is remembered across spaces is a digest that a contract schema accepted, never a plan or a word of it. A memory by the content of the plan was left out: all judges of the load run tell the same story, so it would only have made the test look fast.
- The service's sentence for `"making": true` is read when a page has stopped asking, so it says "try again" (review of #1083). While the page asks, it shows its own line.
- The waiting limits stay, and so does the load run's own limit of 30 seconds for a page that is only busy.
- The two last places of the twelve are for addresses that have nobody inside (review of #1073, L1). Money that nobody settled is not waited for after 50 seconds, when every call has ended (L2).
- Tried and taken out: remembering the shades of a brand colour. It hid the rule that colours that cannot be worked out are an error, for five per cent of one company.
- Both compiler runs of a company stay: one is of the approved plan, one of its copy for the practice system, and either may refuse.
- The pin test finds a build wherever it stands in a workflow, and `--from=` in the demo's Dockerfile (review of #1093, M1 and L1). It only refuses more; the partner's approval on #950 is for this file.
- The image job is not repeated when it fails (M2): that would hide what it is there to show. It prints the processor's name.

## Files touched
`services/studio/`, `services/blueprint/validator/`, `services/blueprint/registry/admission.py`, `services/blueprint/compiler/`, `services/blueprint/adapter/contract.py`, `services/discovery/interview/apply_answers.py`, `infra/dev/docker/tests/test_erp_040_pin_manifest.py`, `.github/workflows/online-demo-image.yml`

Cross-lane: approved by partner (chat, 2026-12-25 09:41Z, posted on PR #950), for `infra/dev/docker/tests/test_erp_040_pin_manifest.py` only.

## Tokens or cost
Unknown. No AI call; the load runs talk to a stand-in.

## Not checked
The real host. Typed questions to the real AI.

## Next step
WEB-062: the review at 629973544 passed (RULES 42 PASS; its one Low, a test that failed when run alone, is fixed). #1091 is merged into this branch at 55a82db4: the check of a plan has one name, `plan_errors`, and reads the whole plan in a decision. The page's own line for `"making": true` is part of #1083, so both go to the host together.

## The demo branch, later the same day
WEB-062: `web-062-online-service` took in #1093 joined with #1091, #1067, #1068, #1069 and #1083 (49b68547e). The recorded answer of "Ask your practice company" in the web tests is written again from the service: an invoice paid in part now says so there too. Next: the second walk through the whole demo as a judge, in both languages; first the list of faults, then the fixes.

## The partner side's review at 0692f7f5
- M1: ADR-0175 (Proposed) records the memory of what a schema accepted, the approval as last read, and approvals before companies: why it is safe, what was rejected, what it does not decide.
- L1: "Nothing is shared between judges" above is not exact. Exact: no judge's words, plan or company reach another judge. Two memories belong to the whole process and hold digests only: what a contract schema accepted (`accepted.py`) and the digest of a plan's content (`digests.py`). A decision on a plan takes nothing from either; an approval of a plan adds to the first. The approval of items works out the digest anew; the build behind it may ask the first.
- L2: both bounds are held from above too: at most 1,000 digests, and at most 15 seconds more than an AI call may take.
- L3: figures that no job or test holds are out of the README and the pull request: the processor time of one visit, the times before the change, and fourteen, fifteen and twenty judges. They stay above as what was measured that day. The README's ranges for ten judges now hold the slower runs of the image job too.
- L4: a test for a judge whose company is on its way when no place is free to wait in.
- Three rules broken once each, a named test red each time.
