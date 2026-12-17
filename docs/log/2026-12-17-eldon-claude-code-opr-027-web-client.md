# Session log: opr-027-web-client

Date: 2026-12-17
Author: eldon
Tool and model: claude-code, Sonnet 5.5
Plan IDs: OPR-027

## Summary
The notification list on the updates stream shows an unread count and a mark-all-as-read button (en and ar plurals), tested through the fake feed. The transport, parser, cursor replay and error handling were already merged (#660, #738, #766). Model: Sonnet 5.5. Review fixes (Opus 5.5 review): focus moves to the list heading after mark all as read, a polite status line announces the result, the badge count follows the numbering system, tests cover every Arabic plural form, and the Arabic button text reads "تحديد الكل كمقروء".

## Files touched
- web/app/src/updates/UpdatesView.tsx, UpdatesView.module.css: unread count and mark-all-read
- web/app/messages/en.json, ar.json: notifications.unread, notifications.markRead
- web/app/src/updates/unread.test.tsx: four tests

## Decisions
- Read state lives in memory only, per mount: a reload, a language change or a new client marks everything unread again. Accepted for this screen-only step; the server-side read state makes it persistent.
- Needs a native Arabic read: notifications.markRead "تحديد الكل كمقروء" and notifications.allRead "تم تحديد كل الإشعارات كمقروءة".

## Tokens or cost
Not measured.

## Next step
OPR-027 stays doing: the shell-wide badge (client lifted above home), per-surface reload on revisions, and the server items listed on the row. Web tests: 1385 pass.
