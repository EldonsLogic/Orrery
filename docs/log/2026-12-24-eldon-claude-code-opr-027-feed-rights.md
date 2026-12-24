# Session log: opr-027-feed-rights

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-027

## Summary
The second part of ADR-0097 item 8, stacked on the branch `opr-027-feed-switch-on`: who sees what in the live feed now follows the tenant's real roles and rights, and the feed's limits can be measured with one command. The route stays off.

## Files touched
- services/operate/agui/rights.py: new; the map from screen to role, the resolver and the authorizer, from the generated Tool API definitions and a record reader.
- services/operate/agui/updates.py: `surface_roles` is asked per tenant and once per poll, under the time limit; without a callable the route answers 404.
- services/operate/agui/ports.py: `IdentityAdapter` read a role's `id`, which the identity service does not have, so real roles never matched. It reads `name` and refuses a role without one. The chat stream uses the same adapter.
- services/operate/agui/notifications.py, outbox.py: a notification carries the Blueprint entity of its record for the authorizer; it is never sent.
- services/operate/tests/agui/: new test_updates_rights.py (real generator, real identity service), updates_load.py (the measurement) and test_updates_load.py; two older tests use the map as a function.
- docs/decisions/ADR-0097 (Proposed): items 3 and 8, new item 10.

## Decisions
- Rights come from the `<entity>.get` definition of the applied revision, the source the chat's tools and the search use, so the feed cannot show more than they do. No role list of its own.
- The record is read again for every item and frame. Price: about three identity checks, three definition look-ups and three record reads per item and stream. The measurement shows what that costs.

## Tokens or cost
Unknown.

## Next step
The two real sources (applied definitions, record reader), the producers of the events, the alert hooks and the gateway's cookie session. The pull request lists them.
