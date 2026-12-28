# Session log: web-062-ask-button-words

Date: 2026-12-27
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: WEB-062

## Summary
Took the server part (#1036 at b62f199a, which carries main at b64c6640) into the pages, and changed the words of two buttons of the Ask page so that typing them gives the same figure as pressing them.

| Button | Before | Now |
|---|---|---|
| overdue, English | Which invoices are overdue? | Which customer invoices are overdue? |
| overdue, Arabic | ما الفواتير المتأخرة؟ | ما فواتير العملاء المتأخرة؟ |
| largest_order, English | What is our largest order? | What is our largest sales order? |
| largest_order, Arabic | ما أكبر طلب لدينا؟ | ما أكبر أمر بيع لدينا؟ |

## Files touched
- web/app/messages/en.json, web/app/messages/ar.json: the four texts above
- web/app/demo-pages.json: conflict, both sides kept (notifications from main; reminders and ask from this branch)
- web/app/src/components/approvals/ApprovalsScreen.tsx: conflict in the imports, both sides kept (CompanyLine from main; the link to the reminders from this branch)
- web/app/src/components/shell/SideNav.tsx: the demo's menu came with main and did not know this branch's two pages, so it showed a key in place of a name. Six lines name and draw them, the same as on the demo branch

## Decisions
- "أمر بيع" and not "طلب بيع" for a sales order: it is the word the app already uses. The reader answers both.

## Tokens or cost
Unknown.

## Next step
WEB-062: a read of the change by another model. No native Arabic reader has read the two Arabic texts.
