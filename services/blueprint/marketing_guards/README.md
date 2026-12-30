# Marketing guards (BPL-090)

Status: built and tested on synthetic data. Nothing calls them yet: the marketing component (BPL-059) will, and that is a precondition of live use.

Four duties of [blueprint-modules.md](../../../contracts/blueprint-modules.md) in one entry point, `MarketingGuards`. Every guard gives its answer or raises `MarketingRefused`; any doubt or error is a refusal. `refusal.labels` holds the text for the person (`en`, `ar`), `code`, `reason` and `where` are for our log.

```python
from marketing_guards import Campaign, MarketingGuards, MarketingRefused, Record

guards = MarketingGuards(plan, placeholders=("month", "offer_name"))   # the closed list: a constant in the component's code
```

`plan(tenant_id)` returns `tenant_id`, `tools` (the generated Tool API definitions) and `blueprint` (its `locations` say which branch a warehouse belongs to), all of the revision applied now. It is asked at every call.

## What to call, in this order

| When | Call | Pass |
|---|---|---|
| A segment is shown | `member_count(person, segment_id, people)`, `members(...)` | `people`: every member, found by code, as `Record`. The guard cuts the list to the person's scope |
| The recipient list is frozen | `Campaign(tenant_id, segments, recipients)` | `segments`: a copy of every whole segment the campaign uses, taken at that moment. Keep it with the list |
| The list or the reach is shown | `recipients(person, campaign)`, `reach(person, campaign)` | the campaign as frozen |
| Somebody approves | `check_approval(person, campaign)` | the approver, verified at that moment |
| Right before every send, also in a job: it takes no person | `check_email(content, themes)`; for a message without colours `check_template(content)` | `content`: every text that goes out (template variant, subjects of an A/B test, `fromName` and `postalAddress` of the sender), as approved, before anything is filled in, with each saved block put in. Keep the names of the Blueprint: a refusal names the part by them. `themes`: the resolved `text`, `surface` and `background` this email is drawn with, for `light` and `dark` |

- `person` is the verified `Principal`, never built from a request, with the `kind` from the verified claims.
- A `Record` carries the owner and the places the record has now: read them again at every call. Names come through the ordinary record read, which hides fields; `members` and `recipients` give the records back with `title` and `title_field` empty.
- Label a count as the people this person may see.

## Conditions on the caller (BPL-059)

The guards do not check these. Without each of them the marketing component is not ready for live use.

1. **Approval id:** a send names the approval that released it, and that approval is still valid.
2. **Bound, and compared when the send runs:** what the approver saw is what goes out.
   - At the approval, `check_approval` runs with the verified person who approves. Stored with the approval id: this person's id and roles, the scope and the read rights each role had, and a digest of each of these: the frozen recipient list (record type and id of everybody on it), the content (template, variants, A/B plan), the schedule, and the `themes`. A change to any of them needs a new approval.
   - A planned send runs as a job, without a person. The job does not call `check_approval` and builds no `Principal` from what was stored. It only compares, and the send stops at the first difference and at anything it cannot read. The four digests are the ones of the approval, and nobody on the list was deleted. Each segment is still there and equals its frozen copy (all but its name). The approver is still a member and holds the same roles, asked again from the server's own role source (as `roles_of(tenant, user)` in `services/operate/runtime/schedule.py`); in the Blueprint applied now these roles have the scope and the read rights they had at the approval.
   - From the contracts: list, content hash and schedule ([blueprint-modules.md](../../../contracts/blueprint-modules.md), Sends); an approver who lost the role or the membership voids the approval ([action-policy-table.md](../../../docs/security/action-policy-table.md), section 5). **Open for BPL-059:** the contract does not say how a planned send is checked when it runs, nor what happens if, after the approval, the colours, a segment or the approver's rights changed in another way, or a recipient was deleted. Until it does, the send stops.
3. **Two people:** the person who approves is not the one who created or sends the campaign, and passes step-up.
4. **Each send once:** an approval releases the sends that the contract names for it, each one time. Without an A/B test that is the one send to the list. With one it is the send to the test part of the list and, with `release: preapproved_rule`, the one winner send to the rest that the approved rule computes, `fallback: first_variant` included. With `release: human_approval`, or when `hold_for_human` applies, the winner send has an approval of its own. Condition 2 holds before each of them.
5. **Colours:** the `themes` passed to `check_email` are the colours the renderer draws this email with, not a copy from elsewhere.
6. **Renderer:** it fills nothing but `{{name}}`, letter for letter, with a name of the closed list, once, and only on the content that was checked. The value comes from the approved send and is no identifier of the recipient: no email address, phone number, contact id or token. The values of a product block are no placeholders and are not seen by the guards: code reads them from the record picked on the draft, puts them in as escaped text, and they hold no recipient identifier either. Whether they are the values of the approval or of the send is not in the contract: open for BPL-059. Nothing that is filled in is ever read as a template. Nothing after it (the mail provider included) fills a field in another syntax. The branded engine mails (`print_formats/branded_emails.py`) fill `$name`: marketing content does not go through that code.
7. **Who can approve:** a person with a role over the whole company for every segment: the segment names the role, and the role reads its people. It may be another role for each segment. A person who also holds a role with another scope on the same people, such as the owner with an added branch role, cannot approve and sees no count (RM-015). A branch manager can never approve. So the screen says who can before a campaign is sent for approval.

## What the guards hold to

- Only a verified human is a person here (`kind` is `human`, Q-431 and Q-672(a)). An agent, a service or a caller without a known kind approves nothing and sees no count, people, list or reach. An assistant that answers a person asks with that person's own `Principal`.
- One role of the person is named in the segment's `visibleToRoles` and reads its record type; an empty list means nobody. Roles with different scopes are never added up. An unknown segment, a broken one and one that is not shared answer alike.
- A frozen list opens for a role that the segment named at the freeze and names now.
- An approver covers the whole company for every segment, so an approver sees every recipient, and a refusal tells nothing about the list. A segment that changed since the freeze (all but its name) needs a new list.
- A placeholder is `{{name}}`, letter for letter one of the list. Any other brace, the forms of other mail tools (`*|NAME|*`, `[[name]]`, `<% %>`, `%name%`, `$name`, `@name@`) and all of them written in codes stop the send. `[x]`, `<x>`, `<<x>>`, `__x__` and `||x||` stop it when x is a name of the list, has a `_` in it or is a usual field such as `first name`. Invisible signs in between hide none of them.
- Prices, percentages and brackets pass: `$50`, `$USD`, `20%Cashback`, `50%>> Shop now`, `[New]`. Text that is written exactly like a field stops the send, because nobody can tell them apart: `$ave`, `[Brand name]`, `[Mobile]`, `@__my_store__`, `]]` in a link.
- The list of placeholders refuses a name with a part that gives away an address, a phone number, an id, a link, a login or a token (`emailaddress`, `to_address`, `gsm`, `userid`, `unsubscribe_url`). It also refuses a few harmless ones (`first_aid`, `mid_season`): take another name. A word that no rule knows still needs the eye of the person who reviews the list.

## What they do not do

- They do not replace the approval itself (conditions 1 to 4), consent, or the connector's own checks.
- They do not see a field that reads like ordinary text, such as `[ghost]` or `«name»`, or that has look-alike letters of another alphabet, and not what is filled in: condition 6 covers both. A known placeholder in the host of a link is refused by the Blueprint schema, not here.
- They do not hide that a list is damaged. A wrong or doubled entry refuses the whole list, also for a person who may not see that entry. The refusal names no record and no number. Leaving the entry out would show a count that may be wrong, without a word.
- The fields a filter reads are judged by the validator (`BP-MOD-006`) for the roles the segment names, not for the person's other roles.
- The Arabic texts are not yet read by a native speaker.

Tests: `python3 -m pytest services/blueprint/tests/marketing_guards -q`.
