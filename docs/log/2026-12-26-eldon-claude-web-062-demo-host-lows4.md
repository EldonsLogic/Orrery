# Session log: web-062-demo-host-lows4

Date: 2026-12-26
Author: eldon
Tool and model: claude / opus-5.6
Plan IDs: WEB-062

## Summary
PR #1087 on e4abae19: the Lows of two security reads and of the partner side's review (15:27Z) closed in one commit.

| Point | What was done |
|---|---|
| Secrets in the log folder of Google's program | The finding does not hold for this command, so `demo-prepare` is unchanged: `gcloud secrets versions access` prints with the format attribute `private`, which "Disables log file output" (https://docs.cloud.google.com/sdk/gcloud/reference/topic/formats). That the command uses it was read in an unofficial copy of Google's source, version 562.0.0 (https://github.com/twistedpair/google-cloud-sdk, `command_lib/secrets/fmt.py`, and the command itself in https://github.com/google-cloud-sdk-unofficial/google-cloud-sdk). All read 2026-12-26. The server's own version is UNVERIFIED, so C9 looks into the folder without showing a value, and part "Who can read the secrets" names it |
| Requests that never end their body | One address holds at most 40 requests that announce a body (200 before), so all 3,000 places take 75 addresses and not 15. A body that is not announced (HTTP/2) counts among the 200 only: there it is still 15. `client_body_timeout` stays at 30 seconds: a shorter one costs a slow judge and the attacker only some more bytes. The runbook says what to do (D) |
| "Do not start before" | asks for a green run of the whole try at the named commit |
| Google's builder image | pinned by the digest that `latest` had on 2026-12-26 (https://gcr.io/v2/cloud-builders/docker/manifests/latest, no sign-in; Docker 20.10.24, made 2026-12-24). The version of `buildx` in it was not read by us; the build's first step prints it |
| Strict-Transport-Security | on nginx's own https pages, not over http, once on the service's answers |
| `demo-watch open` when the reset fails | is now tried again every minute, as the runbook said |
| The limit of the month's turn | stands in part D |
| Two runs of `demo-watch` at once | one waits for the other (`flock`, in Debian's util-linux) |
| Cloudflare, port 53, nginx's places | A3 and C3 |
| Q-987, Q-988 | the partner's answers recorded; both stay open for Eldon |

## Files touched
- services/studio/host/: nginx.conf, demo-watch, check_front.py, try_on_linux.sh, try_parts.py, RUNBOOK.md
- services/studio/tests/test_host.py: new cases, each fails without its fix
- docs/open-questions.md: Q-987, Q-988

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: the whole try on Debian at the new commit. It has to show the limit of 40, 3,000 places taken by 77 addresses, the header on nginx's own pages, two runs of the watch and the look into the log folder. Only the real server can show Google's own program, port 53 of 169.254.169.254 and the build with the pinned builder.
