# Session log: web-061-gateway-client-fix-round-3

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W48, for the coordinator)
Plan IDs: WEB-061

## Summary
A preview or an unknown deploy that holds the production settings no longer reaches the gateway, and a weak or published secret is refused. Both come from the partner side's first read of #1205 (M1, and the page's half of L2); the cause sits in this PR. Nothing is live.

## Files touched
- `web/public/src/gateway-port.mjs`: the key has to fit the deploy, and the secret has to look random.
- `web/public/src/gateway-port.test.mjs`, `preview.test.mjs`: tests for production, preview, staging and a missing or unknown value, also through the function entry. The synthetic secrets of the tests changed, because a repeated character is refused now.
- `web/public/README.md`: "Production only", the form of a key id, the log line.
- `docs/decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md` point 4, still Proposed.

## Decisions
- A key id whose environment starts with `prod` works only where `VERCEL_ENV` is exactly `production`, every other one only where it is `preview`. So a staging key on a production deploy is refused as well: real links would go to a gateway that does not know them. Staging is a preview or a custom environment of the project.
- A deploy that says neither gets no port. The log line names the setting that is wrong (`PUBLIC_GATEWAY_KEY_ID` or `VERCEL_ENV`), never its value.
- A key id needs the form the gateway's route already asks for: name, hyphen, number.
- A secret needs at least 16 different characters. 32 random bytes as base64url have about 31.

## Checked
- 155 tests of `web/public` pass, the three new ones were red first. Eight parts of the new rules taken out one at a time: each turned a test red.
- Own security read of the diff: no value of a setting in an event or error text, no way past the check through spaces, capitals or a missing value, no change for a deploy without gateway settings.

## Not checked
Vercel itself. That a custom environment reports `preview` in `VERCEL_ENV` is UNVERIFIED; if it does not, staging answers 503 and logs `setting=VERCEL_ENV`.

## Tokens or cost
Unknown.

## Next step
WEB-061: the runbook's setup step gets "Production only" in #1205, which is joined with this head.
