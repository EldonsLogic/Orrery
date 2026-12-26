# Session log: web-062-demo-host-lows

Date: 2026-12-26
Author: eldon
Tool and model: Claude Code, claude-opus-5-6
Plan IDs: WEB-062

## Summary
One push on #1087: the three Lows of the read of 2ff0eeb0, the repair of the build in B6, and ADR-0176 Accepted.

## Files touched
- `services/studio/README.md`: step 1 builds from the one named commit of the demo branch (ADR-0176)
- `services/studio/host/nginx.conf`: the demo's own page also for 404, 405, 414, 501 and 505, with words that fit every case
- `services/studio/host/check_front.py`: seven more refused requests, http on the port for https among them
- `services/studio/host/RUNBOOK.md`: `buildx` in B6; what holds after new firewall rules fail to load, and what to do at once
- `services/studio/tests/test_host.py`
- `docs/decisions/`: ADR-0176 and its line in the index

## Findings
- The log of the last push said that nginx offers no own page for a request line that it cannot read. That is wrong. In the source of nginx 1.26.3 a named location (`@refused`) needs an address, and such a request has none, so it ended with nginx's own 500 page. A page with a path (`/refused`) works without one. This also covers 414.
- Left: a broken request to port 80 still gets nginx's page, because that part of the front door has none of its own.

## Checks
- `test_host.py`: 97 passed; 7 of them fail on the files as they were.
- Not run: nginx itself. No machine here has it. `check_front.py` proves the page on the next try on Debian (#1084), before a server gets these files.
- Not proved: a whole build with `buildx` at Google. The runbook says so.
- The Arabic of the page is not read by a native speaker.

## Decisions
- ADR-0176 is Accepted: both founders' words are in comments on #1087.

## Tokens or cost
Unknown. No AI call of the product.

## Next step
WEB-062: the try on Debian with these files; the merge into the demo branch, then the named commit.
