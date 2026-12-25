# ADR-0169: What people are told about a scheduled agent, and how it reaches them in the app (OPR-013)

Status: Proposed
Owner: eldon
Approved by: pending. The partner's line-by-line read and the security review (RULES 42) on the PR of this record.

Plan ID: OPR-013. Tier 3 (who may see what an agent did, and two contracts).

## Context
- [ADR-0064](ADR-0064-scheduled-agent-authority-and-budgets.md) item 9 queues a notice for the company's admins when an agent is paused. No real notifier exists, the texts are missing, the owner is told nothing, and nobody hears how a run ended.
- The app has a place for this: the notification list, fed by the company's event stream through `POST /v1/agent/updates` ([updates-stream.md](../../contracts/updates-stream.md), [ADR-0097](ADR-0097-notifications-endpoint-authorization-and-tenancy.md)). Its real feed belongs to OPR-027 and is off. Push and WhatsApp belong to OPR-015.

## Decision
1. **Who is told what.** The owner alone is told how each run ended: finished with nothing to decide, drafts wait, did not finish, stopped at a limit. An agent that may not run is told as what it is: stopped, without a permission it needs, or in a country that is not open for agents yet. When we could not look that up, it is our fault and reads "did not finish". An agent that waits for the cost of an AI call (ADR-0064 item 5) is told as paused: why, that it spends nothing more meanwhile, that it goes on by itself once the cost is known, and that its owner can start it again by switching it off and on. Both need room for another run in its budget, because the unknown call counts with the whole cap of a run; without room the owner can switch it on again when the budget period is over, and the text says so. The owner and the company's admins are told of a pause and its reason. Drafts are counted as the host kept them, after its own last checks, not as the agent wrote them.
2. **Who may know is asked when it is sent, not when it happened.** For the end of a run the owner must still have the role the agent works with. For a pause the owner must still have a role in the company, and the admins are those of that moment. No answer is not "nobody": the notice waits and is tried again. So the store of roles must answer with no roles (`()`) for a person who left, and not with an error: a pause asks for the owner's roles first, and an error there keeps the admins waiting too. When nobody may see it any more, it is dropped and logged without a name. When the list is read, the stream checks that the item names this person and that they may see the surface. It does not know who is still the admin or has the agent's role. So the authorizer that OPR-027 connects must ask that again for `agents`: the end of a run is for its owner while they have the agent's role, a pause for its owner while they are in the company and for the admins of that moment. Until it does, `agents` must stay switched off.
3. **One event is the delivery and its audit.** `agent.notice_sent` in the company's own stream names the people it went to, the agent, the kind and the number of drafts. No amount, name or text. There is one event for all recipients of a notice, so a notice is never half delivered. It names 100 people at most, the owner first; when a company has more admins, the rest are not told, and our log says how many. The one exception is a pause in a company without an admin: the owner is told at once, and the notice waits for an admin. An event that is not written is not a delivery.
4. **A surface of its own, `agents`**, with eleven kinds and the `refType` `agent`. The inbox surface is for customer conversations, and many owners of an agent do not work there. The host's map of roles must allow `agents` to every role that can own an agent, and to admins.
5. **The words are in the catalogue**, in English and Arabic, on the server and in the web client. A test needs a text for each kind. The Arabic is not reviewed yet (ADR-0033).
6. **A notice cannot get lost between the run and the message.** With the cost of a run, in the same transaction, the store keeps "did not finish", to be sent 15 minutes later. The host hands the run over and says what became of it, and that takes its place. So if the worker dies in between, the owner still hears of it. A worker whose round takes long puts that notice off before each further run, so it is not taken for gone. If the run was told as failed too early all the same, the true end follows under the same id and replaces it in the list. It is sent after the wrong news, and also to an owner who has switched the agent off since.
7. **Not more often than it helps.** The same news about one agent comes once in 20 hours. That it may not run, or waits for a cost, is told once, until it runs again or the reason is another one. Each time its owner starts a waiting agent, a new pause is news again. Drafts are always told. An owner who switched the agent off, or is told of a pause, hears nothing more about that run, except of its drafts and of a true end that was told wrongly before (item 6). When a channel is down, only the newest end of each kind waits for an agent.
8. **No company holds back another.** Every company's first notice goes before anybody's second. After one failure that company waits 5 minutes with all of its notices. One tick spends at most about 2 seconds on notices, plus the one call that is under way. The host gives the two lookups its time limit and its share per company.
9. **Earlier.** Notices go out after each run and again after the hand-over, no longer only at the end of the tick.
10. **A stuck notice alerts us.** At the tenth failure in a row, for a single notice after about two days, `on_alert("notice_stuck", company, schedule)` is called and logged: once, until a notice of that kind is delivered. A newer end of a run takes the place of the waiting one and goes on counting its failures, so an agent that runs every day does not hide a broken channel. If the alert itself fails, the next try gives it again. The notice is never dropped. This is no event: our own stream may not name a company. The same hook hears `store_damaged` once, when a row of the store cannot be read and agents are stopped for it (ADR-0167 item 4).
11. **A budget that could not be read is not called used up.** The detail of a refused model call is `budget_refused` only when the budget is exceeded, otherwise `budget_unavailable`. Without this the owner would read that a limit was reached when our meter was down.

## Alternatives rejected
- Use the `inbox` surface: an owner without an inbox role would never see the notices.
- One event for each recipient: a failure in the middle would tell some people twice and others never.
- Decide the recipients when the run ends: a person who left the company meanwhile would still be told.
- Send each notice straight from the run: a slow channel would hold up the agents of every company.
- Put the text or the agent's words in the event: the audit of a company would hold content, and the text could not change language.

## Consequences
- **Nothing reaches a person yet.** The list reads these events when OPR-027 connects its feed and maps the roles. Until then they are only the audit record.
- An agent has no name in the list. An owner with several agents sees that one of them finished, not which one; the frame carries its id for a later link.
- The admins of a company are a required port of the host. In a company without an admin the owner hears of a pause, the notice waits for an admin, and we are alerted.
- [events.md](../../contracts/events.md) goes to 0.9.0 and [updates-stream.md](../../contracts/updates-stream.md) to 0.2.0, both additive. A web client from before 0.2.0 ignores the new frames. A server from before 0.2.0 refuses a request that asks for `agents`, so the server goes first.

## Supersedes
None. It fills in ADR-0064 item 9.
