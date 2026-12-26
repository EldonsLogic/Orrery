# Session log: web-062-whole-product-shell

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-sonnet-5-6)
Plan IDs: WEB-062

## Summary
Package A of the whole-product demo: the online judge demo's menu now holds the product screens in labelled groups, from one page list.

## Files touched
- web/app/demo-pages.json, web/app/src/lib/demoPages.ts: the list of served pages and their groups
- web/app/src/components/shell/{SideNav.tsx,GroupNotice.tsx,DemoConsole.tsx,Shell.module.css}: grouped menu, group line, console gate
- web/app/src/app/(app)/{layout,reports/page}.tsx, app/(staff)/console/layout.tsx: wiring; reports use the sample page online
- web/app/src/components/home/HomeScreen.tsx, home/{port,fixture}.ts: home online shows the sample, without "Live", the ask box or review links
- web/app/src/components/RouteTitle.tsx, messages/{en,ar}.json (shell.group, pwa.pageTitle): titles and words
- tests: demoShell.test.tsx, demoPages.test.ts, pageTitles.test.tsx

## Checks
- Web tests: two cases in src/demo/demo.test.tsx ("lists only the three working screens") still expect the old menu; another writer held that folder. builderLive.test.tsx failed in two full runs under load and passed alone.
- Online build served by services/studio/online.py with the page list opened in a scratch launcher, scripted AI; listed pages viewed in English and Arabic at 375 and 1280.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- WEB-062 package W: online.py reads demo-pages.json and the container copies it; update the demo.test.tsx case with this branch's merge.
- Open: reports intro says figures come from the visitor's records; console component requests mention a server; record import refuses the demo owner.
