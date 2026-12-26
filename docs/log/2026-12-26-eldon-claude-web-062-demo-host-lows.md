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

## Second push of the day: the five Lows of the read of f437432d
1. **Refused requests that name another site, or none.** On port 80 and as plain http on port 443 the two servers for other names now end the connection, also for a broken or too long request. No page there: it would tell a stranger who tries addresses the demo's name. A refused request on port 80 that does name the demo gets the demo's own page. This closes the "Left" above.
2. **`/refused` and the limits.** nginx answers a `return` before it counts a request, and `try_files` after that (source of nginx 1.26.3). The page now lies behind a `try_files`, so every refused request counts. Above the limit the answer is the busy page with 429; on port 80 the connection ends. No loop: nginx counts a request only once, and neither page leads anywhere else.
3. **The old firewall file.** Runbook, part D: the copy before `install.sh`, the lines that put it back, and the one line after a restart of the server. `try_on_linux.sh` does the same with rules that cannot be loaded.
4. **Real checks.** `check_front.py` reads plain sockets to the last byte (also a page without a status), sends 2,000 requests for the refused page in one go, and has a second mode for a closed demo. `try_on_linux.sh` runs both.
5. **ADR-0176 is left as it is.** It is Accepted, and AGENTS.md and RULES 14 say that an accepted ADR is superseded and not edited; they name no exception for a branch that is not merged. For the founders, what the comparison of its Decision with the two questions shows:
   - Asked and answered: one exact, named version; read by both sides for security; no serious finding open; never an unread version; the same for each later version. The partner's card also said that judges wait for the full review, the traffic test and Eldon's word.
   - Written by the author, and in neither question: that each side reads "with a different model"; the full 40 characters, written on #950; item 3 (the package is made only when the newest commit is the named one); and that the decision allows "the installation on the demo's own server for our own tests".
   - The partner's option A was marked "(recommended)". The quote in the ADR leaves that out. Eldon's question said "I recommend yes".

Checks of this push: `test_host.py`, `test_container.py` and `test_check_proxy.py`, 157 passed; `check_docs.py` and `check_repo_hygiene.py` pass.
Not run: nginx with these files. The next try on #1084 has to show it before a server gets them.

## Third part of the day: the five Lows of the read of 836c55d8, and N1, N2 and N4 of the partner side's review of 2ff0eeb0
1. **"Closed" means closed.** `check_front.py` now also says what became of a connection. A server that keeps the line open without a word fails the check ("still open, the server did not end the connection"), and so does a port that nobody listens on ("no connection").
2. **The limit over http has a lower bound.** Both ports have one counter in nginx, and the 2,000 requests on 443 fill it. So the check waits 3 seconds, which gives back 180 requests, and then all of 100 requests over http must be answered. 500 more must end with a cut connection. Only the first 100 are counted exactly: nothing cuts that connection, so TCP brings every answer. How many answers of the second round arrive before the cut does not matter.
3. **No load to a stranger.** Before the wrong passcodes, the 300 connections and the 2,600 requests the address has to show our demo: `/healthz` of the service and "Seshna" as the title of the sign-in page. Otherwise the check ends with `STOP`. In a local test a stranger's address got 411 connections before, and now fewer than 45 single requests.
4. **The way back (runbook, part D)** covers an `install.sh` that ends with `STOP` or an error. The restart line is tied to it with `&&`. Everything that stays new is named.
5. **"No page can be reached"** after a restart with rules that cannot be loaded: `try_on_linux.sh` now stops the three units, starts them again as a restart does and asks both ports. The runbook says that the whole machine is not restarted for this.
6. **N1, the turn of the month (`demo-watch`).** When the kernel refused once to start the count again, the next run took the new month for an old one, and the site stayed closed without a further message. Now the new month is written down, in memory and on the disk, only when its count has started. Until then each run tries again and ends with an error, which sends the message once an hour. The closed page goes with the first start that works, also after a restart of the server and with a full disk. While it waits, the count on the disk stays the one of last month; a restart of the server in that time begins the new month at zero.
7. **N2:** the runbook says at both places that `demo-firewall replace` starts the 400 MB of the day again for every address. **N4:** Q-987 (400 or 200 MB for one address) and Q-988 (ADR-0176 without the condition of the question), both open, for both founders.

Checks: `test_host.py`, `test_container.py` and `test_check_proxy.py` pass (172). Thirteen single fixes were taken out one at a time on a copy, and each time a test failed. The new way of reading a connection was tried on real TLS with Python 3.9.6 and 3.15.2. `check_docs.py` and `check_repo_hygiene.py` pass.
Not run: nginx, nft and systemd with these files. The whole try on Debian (#1084) has to run on the final commit.
