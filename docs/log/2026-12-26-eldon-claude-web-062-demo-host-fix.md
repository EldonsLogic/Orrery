# Session log: web-062-demo-host-fix

Date: 2026-12-26
Author: eldon
Tool and model: Claude Code, claude-opus-5-6. The second read that it answers was done by claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
One push on #1087 that answers the second read of 2776f666a (no Blocker, no High, two Medium, five Low).

| Finding | What changed |
|---|---|
| M1, the demo branch does not hold these files yet | The start of the runbook says the order: #1087 is merged into the demo branch, then the commit is named, then both sides read it. B6 stops when the commit does not hold this folder |
| M2, ADR-0141 item 10 says `main` | ADR-0176, Proposed: one named commit of the demo branch that both sides have read. It waits for both founders |
| L1, the condition for judges | At the start of the runbook and in A9 |
| L2, the check in B6 | The newest commit of the demo branch must be exactly the named one. All steps are one chain, and the package of last time goes first |
| L3, the default page for 413 and 400 | A page of the demo's own in both languages. `check_front.py` checks it on the real server |
| L4, the PR text | It says for which commit run 51823839638 stands |
| L5, C7 and part D took the firewall's table away | `demo-firewall replace` puts new rules in the place of the old ones in one step. The test message of the watch no longer touches the firewall |

## Files touched
- `services/studio/host/`: `RUNBOOK.md`, `demo-firewall`, `nginx.conf`, `check_front.py`, `try_on_linux.sh`
- `services/studio/tests/test_host.py`: 9 more cases; 10 of 94 fail on the files as they were
- `docs/decisions/`: ADR-0176 and its line in the index

## Checks
- `test_host.py`: 94 passed, also with the scripts run by dash, the shell of Debian.
- Not run: nft and nginx themselves. No machine here has them, and the try on Debian (#1084) was not started. It holds a new proof for rules that cannot be loaded, and runs `check_front.py` with the new check. Run 51823839638 is from before these changes.
- A request whose first line nginx cannot read at all still gets nginx's own page, because nginx looks for no other one then. No browser sends such a request.

## Decisions
- ADR-0176, Proposed.

## Tokens or cost
Unknown. No AI call of the product.

## Next step
WEB-062: both founders on ADR-0176; the try on Debian with these files; the merge into the demo branch, then the named commit.
