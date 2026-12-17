# LEG-017: GPL distribution research (hybrid, on-premises and other copies)

**AI research, not legal advice; not a counsel opinion.**

Status: research record. Owner: eldon. Plan row: LEG-017. Builds on [gpl-saas-boundary.md](../research/gpl-saas-boundary.md) (LEG-006) and [ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md); it repeats that note only where a distribution question needs it. All sources accessed 2026-12-17 unless a line says otherwise. Labels: CONFIRMED (primary text read), INFERENCE (our reading of a primary text), UNVERIFIED (no primary source settles it).

## Answer
1. **SaaS-only, headless, behind our gateway, no copy handed to anyone: no source-offer duty** for the GPL-3.0 apps (ERPNext, HRMS, Webshop). GPL-3.0 has no network clause; using the software over a network is not conveying, and works we do not convey may be run and modified "without conditions" (S1 s.0, s.2). CONFIRMED.
2. **The AGPL is different and stays out.** AGPL-3.0 s.13 makes a modified version offer its Corresponding Source to "all users interacting with it remotely through a computer network" (S2). GPL-3.0 s.13 extends that network duty to any combination of a GPL work with an AGPL work (S1 s.13). So one AGPL app installed with modifications in the same engine image brings a source offer to every network user for the combination. CONFIRMED (text); our exposure is INFERENCE.
3. **Any act that hands over a copy is conveying and brings the full GPL duties**: licence text and notices, Corresponding Source to recipients (s.6), the whole conveyed work, including our in-process apps if they are combined works, licensed under the GPL (s.5(c)), downstream licences (s.10), and, for consumer devices, Installation Information (s.6). CONFIRMED (text).
4. **On-premises and hybrid delivery stay blocked.** This research does not meet [ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md) decision 5 (counsel plus a new ADR before anything that conveys a copy) or [ADR-0029](../decisions/ADR-0029-engine-disclosure-wording-and-saas-only.md). Those rules stand unchanged.

## Licences of the engine apps

| App | Licence | Label | Source |
|---|---|---|---|
| Frappe Framework | MIT (not GPL; `app_license = "MIT"`) | CONFIRMED | S3, S4 |
| ERPNext | GPL-3.0 (`license.txt`; hooks `app_license = "GNU General Public License (v3)"`; file headers "License: GNU General Public License v3. See license.txt") | CONFIRMED | S3, S5 |
| HRMS | GPL-3.0 (`license.txt`; same hooks string) | CONFIRMED | S3, S5 |
| Webshop | GPL-3.0 (`LICENSE`; same hooks string; README "Licensed under the GNU GENERAL PUBLIC LICENSE V3") | CONFIRMED | S3, S5 |
| Payments, Builder, Wiki | MIT | CONFIRMED | S3 |
| CRM, Helpdesk, Insights, Gameplan, LMS, Drive, Print Designer, Books, Press | AGPL-3.0 (blocklisted, ADR-0074 rule 7) | CONFIRMED | S3, S4 |

- Frappe's legal page: ERPNext is "GNU General Public License v3.0 (GPLv3)"; other apps are "As specified in the respective repository"; you "may build and sell applications, provided you comply with the applicable software license". It says nothing about SaaS, hosting, self-hosting or distribution (S4). CONFIRMED.
- **GPL-3.0-only or -or-later: not settled.** The "either version 3 ... or (at your option) any later version" lines in each `license.txt` are the licence's own "How to Apply" appendix, present in every copy, not Frappe's choice. The hooks string and file headers say only "v3". GitHub reports the SPDX id `GPL-3.0`, which SPDX marks "deprecated since license list version 3.0" because it does not say which (S6). UNVERIFIED. It matters only once we convey.

## What counts as distribution (conveying)
GPL-3.0 s.0: to "convey" is propagation "that enables other parties to make or receive copies. Mere interaction with a user through a computer network, with no transfer of a copy, is not conveying." "Propagation includes ... distribution ... making available to the public" (S1). The FSF: putting software "on a public web or FTP server" is making available (S7 #v3MakingAvailable).

| Channel | Conveying? | Duties if it happens | Label | Source |
|---|---|---|---|---|
| Customers use the product through our gateway and web app (engine headless, ADR-0016) | No | None from the GPL | CONFIRMED | S1 s.0, s.2; S7 #UnreleasedMods, #GPLRequireSourcePostedPublic |
| Engine JS or CSS from ERPNext, HRMS or Webshop served to browsers | Yes: the browser receives a copy | Source and notices to those users | INFERENCE (FSF reading) | S1 s.0; S7 #v3MakingAvailable; gpl-saas-boundary.md row 4 |
| On-premises install on customer servers | Yes | Full s.4 to s.6 duties; our in-process apps go out under the GPL if combined works | CONFIRMED (text) | S1 s.0, s.5, s.6 |
| Install in the customer's own cloud account (customer-controlled) | Yes: the copy sits in another party's control; the s.2 "facilities for running" exception covers running the work for *us*, not for the customer | Same as on-premises | INFERENCE | S1 s.2 |
| Reseller, white-label or partner image | Yes | Same, plus their downstream rights (s.10) | CONFIRMED (text) | S1 s.0, s.10 |
| Our mobile or desktop app with **no** engine code (talks to our API) | No GPL duty from the engine | None | CONFIRMED (text) | S1 s.0 |
| Mobile or desktop app that bundles engine code or assets | Yes | Source and notices; if the device is a "User Product" (consumer goods), s.6 Installation Information, the methods "required to install and execute modified versions". Whether app-store terms can be met alongside the GPL: no FSF FAQ entry found | CONFIRMED (text) / UNVERIFIED (app stores) | S1 s.6; S7 (#Tivoization; no app-store entry) |
| Copies to our own employees for work | No | None | CONFIRMED (FSF) | S7 #InternalDistribution, #v3CoworkerConveying |
| Copies to contractors who modify for us, or hosting providers who run it for us | Yes, but permitted by s.2 only "exclusively on your behalf, under your direction and control, on terms that prohibit them from making any copies ... outside their relationship with you", and only if we "comply with the terms of this License in conveying all material for which you do not control copyright" | Direction-and-control terms in the contract; licence and source available to them for the GPL parts | CONFIRMED (text) / INFERENCE (what each set-up requires); no FSF FAQ entry on contractors found | S1 s.2 |
| Copies between our own group companies | Decided by local copyright law; the FSF answers "The GPL does not and cannot override local laws" | Treat as conveying (ADR-0074 rule 13) | UNVERIFIED | S7 #DistributeSubsidiary |
| Raw engine database dump or full site backup to a customer | Possibly: it holds DocType JSON, print formats and report definitions | Treat as conveying (ADR-0074 rule 5) | INFERENCE | gpl-saas-boundary.md rule 5 |
| Code escrow for a customer | Yes once released to the beneficiary; deposit with an escrow agent is UNVERIFIED | Treat as conveying | UNVERIFIED | S1 s.0 |

## Conclusion
- SaaS-only delivery as ADR-0016 runs it (headless engine, our gateway, no engine assets to clients, no copies out) triggers no GPL source-offer duty. The only network-triggered duty in this family is AGPL s.13, which ADR-0074 rule 7 already keeps out.
- Every hybrid or on-premises form is conveying. It is lawful under the GPL if we comply, but compliance means shipping source and notices and licensing our in-process apps under GPL-3.0 (ADR-0083 already labels them GPL-3.0-or-later) and keeping proprietary logic in separate services (ADR-0074 rule 9, ADR-0080). The licence text does not forbid it; our own rules (ADR-0074 rule 3 and decision 5, ADR-0029) block it until a new ADR and counsel.
- Points no primary source settles (UNVERIFIED): whether GCC and Egyptian courts apply the GPL as written and how the written-form rules treat an unsigned licence (ADR-0074 uncertainties 1, 3, 7); intra-group copies; whether renting cloud servers hands over a copy; database dumps; escrow; app-store compatibility; GPL-3.0-only vs -or-later; whether our in-process apps are derivative works (FSF view only, no court).

## Rules to lock (proposals only; this record changes no rule)
1. Name the conveying events in one place: on-premises, customer-controlled cloud, reseller or white-label images, bundles with engine code, raw dumps or site backups, escrow, intra-group copies. Today they are spread over ADR-0074 rules 3, 5 and 13 and ADR-0080.
2. A conveying-delivery ADR must include the compliance package: source offer, notices, GPL-3.0 for in-process apps, Installation Information check for consumer devices, and the direction-and-control clause for contractors and hosts.
3. Keep the AGPL blocklist and add GPL s.13 as the reason: one AGPL app in the image, when we modify the program, makes the combination subject to the network source offer.
4. Superseding ADR to point ADR-0002 line 19, ADR-0029 and ADR-0074 decision 5 at this record instead of the closed LEG-017 row.

## Sources (accessed 2026-12-17)
- S1 GNU GPL v3 text. Official: https://www.gnu.org/licenses/gpl-3.0.html (HTTP 429 to WebFetch and 403 to curl on 2026-12-17, not read from gnu.org). Read from the verbatim copy in ERPNext: https://github.com/frappe/erpnext/blob/develop/license.txt (via the GitHub contents API), sections 0, 2, 5, 6, 10, 13.
- S2 GNU AGPL v3 text, section 13. Official: https://www.gnu.org/licenses/agpl-3.0.html (HTTP 429 and 403 on 2026-12-17, not read). Read from the copy in Frappe CRM: https://github.com/frappe/crm/blob/develop/LICENSE
- S3 GitHub licence API: https://api.github.com/repos/frappe/{frappe,erpnext,hrms,webshop,payments,builder,wiki,crm,helpdesk,insights,gameplan,lms,drive,print_designer,books,press}/license
- S4 Frappe, Licence and trademark: https://docs.frappe.io/legal/others/license-and-trademark ; Frappe hooks: https://github.com/frappe/frappe/blob/develop/frappe/hooks.py
- S5 App hooks and headers: https://github.com/frappe/erpnext/blob/develop/erpnext/hooks.py , https://github.com/frappe/hrms/blob/develop/hrms/hooks.py , https://github.com/frappe/webshop/blob/develop/webshop/hooks.py , https://github.com/frappe/erpnext/blob/develop/erpnext/accounts/utils.py (header), https://github.com/frappe/webshop/blob/develop/README.md
- S6 SPDX, GPL-3.0 (deprecated identifier): https://spdx.org/licenses/GPL-3.0.html
- S7 FSF GPL FAQ: https://www.gnu.org/licenses/gpl-faq.en.html (anchors #UnreleasedMods, #UnreleasedModsAGPL, #GPLRequireSourcePostedPublic, #InternalDistribution, #v3CoworkerConveying, #DistributeSubsidiary, #v3MakingAvailable, #Tivoization; searched for app-store and contractor entries, none found)
