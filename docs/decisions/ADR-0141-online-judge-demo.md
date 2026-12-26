# ADR-0141: A public, made-up-data copy of the interview demo for championship judges

Status: Accepted
Owner: eldon
Approved by: both founders on 2026-12-24, both on #943: Eldon at 09:21Z ([answers](https://github.com/EldonsLogic/Orrery/pull/943#issuecomment-8027976365), after "Approve the plan" in chat on 2026-12-21), the partner at 09:48Z ([one yes for a card of five points](https://github.com/EldonsLogic/Orrery/pull/943#issuecomment-8028701929)): items 3, 4, 5, 7, 10 and 11. Nothing goes online before the security review of the whole service has passed and Eldon has given his word on the day. On 2026-12-25 the partner also said yes to what was still open, in chat at 13:37Z, in the partner's own words "the online demo: [...] 10. A [...] card 10: A" ([#1076](https://github.com/EldonsLogic/Orrery/pull/1076#issuecomment-8067703249)); A on that card reads: accept all of these points. They are signing out (item 6), the search words (item 7), the busy times and the pseudonymous address (item 8), and the limits of 0.25 dollars per space and 1 dollar a day per address (item 5). This is an answer to a card, not a read of a pull request. Not asked: that one address holds at most ten of the twelve places for approvals; it only makes item 8 fairer. A share per address was asked for by the security read of the partner's side on the same day ([#1076](https://github.com/EldonsLogic/Orrery/pull/1076#issuecomment-8065083767)). The partner's condition for going online: after "Start again" a late answer is not saved any more (item 8, with its tests). Tier 3: the line-by-line review and the security review of the service are pending.

## Context
Judges of the Dubai Create AI Agents Championship must be able to open the agent themselves, with nothing to install, until
the event ends. Today the interview, the plan and the approval run only on a founder's machine: Q-896 (the page holds a
token), ADR-0133 (test-only sign-in parts) and ADR-0139 (AI use) each allow local use only. The gateway sign-in that a
customer-facing host needs does not exist yet.

ADR-0133 and ADR-0139 are themselves only Proposed. This record also touches ADR-0007 (one account per person: here judges
share one passcode and have no account), ADR-0016 (the engine is invisible: this holds here too) and ADR-0018 item 5 (only
made-up data on a host abroad: a judge may type something real, item 11).

## Decision
A second, separate host, `services/studio/online.py`. The local host (`apphost.py`) keeps its loopback lock.
It comes to main in several pull requests of WEB-062: first the storage with its limits (`online_store.py`) and the test
phone (`demo_phone.py`) in #943, last `online.py` itself.

1. **Purpose and data.** One made-up-data demo behind one shared login. No customer, no pilot, no real data. The screen says
   so, says that an AI service reads the messages, and says when answers are deleted. It ends on a set day (item 3).
2. **Spaces.** Each browser that signs in gets its own space with its own tenant id, interview, plan, approval and AI limit.
   A space is one runtime object; nothing is looked up across spaces.
3. **Sign-in (exception to Q-896).** A long shared passcode opens a space. The browser holds a random `__Host-` cookie:
   HttpOnly, Secure, SameSite=Strict, set again at each visit so that it lasts as long as the stored words. The database holds only its digest, tied to the passcode: a new passcode ends every session. The page never holds a token. Every POST needs our own
   Origin. The screens and the service share one origin, so there is no cross-origin access.
   **End day.** The host's settings name it (`DEMO_END_DAY`), and without one the service does not start. From that day on
   (UTC, the server's clock) it takes no sign-in and makes no AI call, and the sign-in page says in both languages that the
   demo has ended and where to write. "Sign out" and the 30 days go on deleting. A founder sets the day when the host is
   deployed.
4. **Approval (extends ADR-0133 beyond loopback, for this host only).** The real identity and MFA services still demand a
   fresh code for each decision, accept each code once and lock after repeated wrong codes. The code is shown to the signed-in
   judge in a box marked "Test phone", with the words "In real use, this code is only on the owner's phone". It shows how
   approval works; it does not prove who approves. The test-only signer, stores and box protect only made-up data here.
5. **AI (extends ADR-0139 beyond this machine, for this host only).** The same adapter, metered router, masking and prompt; a typed question to the practice
   company (item 7) has a short prompt of its own.
   A stored ledger reserves the worst-case cost of each call before it is sent: 0.25 US dollars per space, 1 for all spaces
   one address opened on one day, 3 per day and 50 in total. Eldon also sets a monthly limit at the provider; that is a setting there, outside our code. A crash or an unclear failure leaves the reservation charged. At a limit the interview goes on without the AI.
   The ledger takes only whole amounts, a space it knows and a reservation that is still open. A cost above its reservation
   counts in full. A full disk or any other database error means that the call is not sent.
   For a hosted use, ADR-0139 asks for our gateway service, a data processing
   agreement, approved region routes and a security review. This host runs without the first three, for made-up data only.
   The AI provider keeps what it receives for a time: it says up to 30 days, with exceptions, such as up to 2 years when its
   safety systems flag it (ADR-0139 has the source). "Start again" and "Sign out" delete nothing there.
6. **Storage.** One SQLite file on the host's encrypted disk, which only the service's own user can read. One process holds it
   while it runs; a second one cannot open it, so it does not start. That lock belongs to the process, and the system drops it as soon as the same process opens and closes the file in any other way. So only `online_store.py` opens the file, and the disk is the container's own, no network share. It holds the interview answers with the owner's words, the visitor's
   conversation, the draft's creation time, counts and AI cost. Disk encryption and backups are host settings, UNVERIFIED
   until the host is set up. The conversation is both sides of the chat. `GET /v1/demo/conversation` serves it back to the
   space's own cookie, so it shows again after a page change or a reload. It holds the latest 100 messages, at most 40,000
   characters in all; older ones are dropped, and a message that names the engine is left out. The store itself refuses an
   interview with its conversation, or a practice company, of more than 400,000 characters, and keeps the earlier one. Stored answers are untrusted
   and pass the interview's own validation when read. The common shapes of phone numbers, e-mails and IBANs, and most numbers of 8 digits or more, are
   masked before storing, in the conversation, in the owner's quoted words and in typed answers such as the company name.
   Names and short local phone numbers are not masked. Company registration and VAT numbers stay in their answers, because
   those questions ask for them. A space, with its answers and
   conversation, is deleted 30 days after its last visit; "Start again" deletes both at once. Host backups last 7 more days.
   The sealed approval log is in memory only. What is stored is a mark for each decision: a digest of this space, the kind of
   decision, the plan and the planned price, keyed with the host's secret. After a restart the screen shows exactly that plan
   as approved, rejected or sent back for changes. A rejected plan can never be approved again, at any price (until Start again deletes the decisions with the interview), and a plan sent
   back not at the price it was shown with (also only until then), as in the product's flow. A changed answer makes another plan, which needs a decision of its
   own, and a mark written into the database without the secret does not count. The mark shows how the product behaves; it
   is not evidence of who decided. Beside the latest approval stands the digest of the plan it was given on, covered by the
   same mark.
   The practice company (item 7) is one more stored answer per space, at most 400,000 characters, for all its pages together:
   the build steps, the made-up month, what waits for a person, its records, and the figures of home, reports and
   departments. It is made on the server from the plan the space's owner approved, never from anything the browser sends:
   each part compares the plan with the digest stored at the approval and refuses any other. It comes back only for exactly that plan and to the space's own cookie. A seal keyed with the host's secret ties the
   stored text to the space, the plan and the version of the code.
   Beside it are stored the numbers of the documents the judge approved in it, for example `INV-0003`, with a seal of their
   own for this space and plan: no time, no name and no amount. The browser sends such numbers and the digest of the plan they were shown for, and nothing else; the server
   takes only those its own month holds for a person, a payment only with or after its invoice, and works out every page again from the month and this one list, so no
   two pages can disagree. A newly approved plan starts with an empty list. All of it lives in the space's own row, so "Start
   again", "Sign out" and the 30 days delete it with everything else.
   "Sign out" also ends the session: no cookie opens that space again, and nothing is saved in it any more. Its row stays
   without content until the 30 days are over, because its AI cost still counts for its address.
7. **Screens.** Every product screen is served, except the product's own sign-in and password pages, which the passcode page
   replaces. The screens stand in four groups, and each page of the last three says whose data it shows. The menu shows every page
   of the four groups, on each of them.
   - *Your plan*: Chat, Business blueprint, Owner approval.
   - *Your practice company*: practice build, test month, approvals, payment reminders, home, questions about the company,
     records, reports and departments. Here the judge decides in the place of the plan's own approvers, and the page says so and that the decision changes
     this practice company only. These open only after this space's owner has approved the plan. Code computes them from that plan and made-up
     sample records; the AI may only choose which question was asked, when code cannot place the typed words, and it gets the words and our list
     of questions. The common shapes of phone numbers, e-mails and IBANs, every number written in digits, the names of the practice company's customers, suppliers and
     items, and its document numbers are hidden; other words a judge types, people's names and misspelt names included, go
     as typed. Records, figures, the plan and other judges' data are never sent with a question. The words of a question are
     not stored. A reminder is a text to
     read and copy; nothing can send it. The build and the test month run on an in-memory
     stand-in for the engine, and every page says that no real system has been built. The checks a practice build counts are
     checks inside the practice company; they say nothing about the real system. The build tracker never shows Build,
     Simulate or Live as done.
   - *More of the product*: screens for parts outside the plan, among them users and roles, with fixed data of a made-up
     company, marked as such.
   - *What our own team uses*: our staff console with sample customers, marked as such.

   Nothing in the last three groups sends, pays, files or publishes anything or calls another service, except the AI that
   picks a question, as above. What a visitor types there stays in the browser, except a typed question and the words of a search,
   which go to the service and are not stored (the search words added on 2026-12-25; partner: yes on 2026-12-25). Decisions on practice approvals are kept and deleted with the space. The
   service holds one list of page addresses, `web/app/demo-pages.json`, the same one the menu is drawn from; any other address
   leads back to the sign-in page, and from there to Chat. A missing or wrong list stops the start. A result from our real
   engine is shown only as a dated record of a CI run of the sample company's plan.
8. **Limits.** Message length, messages per space and day, new spaces per day and per address, wrong passcodes per address
   (after 10 only the right one is still taken, after 100 none for 15 minutes, so guesses are not answered without end and
   nobody can lock out judges at other addresses; judges behind one shared address can be locked out together, see the README), one message at a time per space, one practice build at a time with three more waiting (then "busy, try again"), each
   build, each approval in it and each typed question that the AI reads counted as one of the space's messages of the day, body size per route, and a time limit on every step that waits for a visitor: 5 seconds for headers, 15 for a body, 30 to read the
   reply. The number of requests is limited in three steps (`pace.py`): per space 60 at one moment, 2 a
   second and 3 being answered; per address 300, 10 a second and 6 with 4 more waiting, wide because judges may sit in one room; and for the whole
   service 12 of the 48 threads, so that the health check, the pages and signing in always have one. Who is over their space's
   request rate takes nothing from the people at the same address. A chat message waits for the AI for seconds, so it takes
   a place of its own, one per space and 24 in all, and none of the pages, and so does a question to the practice company; until the AI has answered, a page of the same judge
   that needs the answers is refused as busy and holds no place. An approval, of the plan or in the practice company, waits for its
   turn in the same 24 places, one per space: one is worked out at a time, first come, first served, twelve at most with the one at
   work and ten of them for one address, for at most 15 seconds. At most 10 of the 24 are for questions (both added on 2026-12-25; partner: yes on 2026-12-25; the ten for one address were not asked). The time limits hold per connection. More connections than the 48 threads wait their turn, so one burst, with no
   reconnecting, stops the service for about (connections / 48) x limit: with 16 threads and without a proxy, on macOS over localhost, 160
   unfinished headers stopped it for about 50 seconds, 64 slow bodies for 60 and 64 unread 20 MB replies for 98. A host proxy
   is therefore required that receives each whole request before passing it on, takes the whole reply from the service at
   once, caps connections and is the only way in. `services/studio/check_proxy.py` must pass on the real address before
   going online. An address is stored only as a digest keyed for one day. That digest is pseudonymous, not anonymous: whoever holds
   the host's secret and the database file can find the address by trying them all, and it stays with a space until the space is
   deleted, 30 days after its last visit (added on 2026-12-25; partner: yes on 2026-12-25).
   Rule: questions and payment reminders have a line and a pace of their own, so that they can never hold up another
   judge's approval: per practice company 20 at one moment and then one every 5 seconds, per address 200 and then 3 a second
   (19 judges at one address asked 153 times in a minute in a load run). Sign out and Start again work at once, also while
   the AI is answering or a practice company is being made; what comes back later is thrown away.
   Tests that hold it: `test_leaving_works_at_once_and_what_the_ai_says_later_is_thrown_away` (a typed question, a message, the
   kind of business) and `test_a_build_that_ends_after_start_again_leaves_nothing_behind` (a practice company).
9. **Logs** hold event names, counts, timings, the start of a space's id and error types: no message, name, code, cookie
   or passcode. When a daily or total limit is reached, one founder gets one message a day per limit through a webhook whose address is a host secret; it names
   the limit and nothing about a judge.
10. **Where.** One small container in Frankfurt, deployed by hand from reviewed code on `main`. Made-up data may be hosted
    abroad (ADR-0018 item 5); for what judges type, see item 11. The AI key and the passcode live only in the host's secret store.
11. **People's data.** Judges type their own words. The page asks for made-up details, but a judge can still type a real
    name, company or number, and that can be personal data.
    - *Hidden or not:* the common shapes of phone numbers, e-mails and IBANs, and most long numbers, are hidden before storing
      and before the AI (items 6 and 7, ADR-0139). Names, places and short numbers are not, nor, in our storage, the
      registration and VAT numbers given as answers.
    - *Where it goes, and for how long:* to our host in Frankfurt, until 30 days after the last visit, and 7 more days in
      backups; and to an AI provider abroad, for up to 30 days, longer in some cases,
      such as up to 2 years when its safety systems flag it (item 5). "Start again" and
      "Sign out" delete it on our host at once, not in the backups and not at the provider.
    - *The visitor's address* is personal data too: the store keeps only a keyed digest of it (item 8). What the host
      platform logs is UNVERIFIED.
    - *Notice:* it comes before the passcode on the sign-in page, so before the first word. It says in Arabic and English what
      is kept, where and for how long, how to delete it, what the AI provider may keep, and whom to write to: hello@seshna.com.
    - *Ground (decided by Eldon on 2026-12-24):* the judge reads the notice before the passcode and chooses to go on.
    - *Law:* which law applies, and whether this ground and the copy at the provider are allowed under it, is UNVERIFIED; no
      counsel has answered. What the repo has: [the PDPL of Saudi Arabia and of the UAE](../compliance/data-protection-and-residency.md),
      [Egypt's Law 151 of 2020 and Qatar's Law 13 of 2016](../compliance/data-protection-egypt-qatar.md),
      [Saudi rules on AI calls abroad](../compliance/cmp-019-saudi-ai-and-hosting-rules.md), and questions 8 and 10 and the
      privacy notice in the [legal checklist](../legal/checklist.md).

## Alternatives rejected
- Wait for the gateway sign-in: it will not exist before the deadline.
- The judge's own authenticator app: stronger, but it adds a phone and an app to a ten-minute visit.
- No approval step online: judges could not finish the task, and the owner's approval is the point of the product.
- Opening the local host to the internet: it has one owner, one lock and a token in the page.
- Several server processes: the approval state is in memory, so one process serves everyone.

## Consequences
- This is not a production path and no template for one. A customer-facing host still needs the gateway, durable identity and
  approval stores, a real signer, a data processing agreement and regional AI routes.
- Before going online: the AI library's dependencies and `gunicorn` get their licence review, and the host's client address
  header is checked, because the limits per visitor count by that address. The service refuses to start on a public address
  without that setting, and refuses every sign-in, with a message to a founder, when the header holds no usable visitor address.
  The last entry of the header counts: it is the one the host's own proxy added. IPv6 visitors count per /48 network.
- On the end day sign-in and the AI stop by themselves (item 3). Then Eldon deletes the host, its disk
  and its backups, the AI key and the passcode.

## Supersedes
none
