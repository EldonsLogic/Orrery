# Marketing guards (BPL-090)

Status: built and tested on synthetic data. Nothing calls them yet: the marketing component (BPL-059) will, and that is a precondition of live use.

Four duties of [blueprint-modules.md](../../../contracts/blueprint-modules.md) in one entry point, `MarketingGuards`. Every guard gives its answer or raises `MarketingRefused`; any doubt or error is a refusal. `refusal.labels` holds the text for the person (`en`, `ar`), `code`, `reason` and `where` are for our log.

```python
from marketing_guards import Campaign, MarketingGuards, MarketingRefused, Record

guards = MarketingGuards(plan, placeholders=("month", "offer_name"))   # the closed list: a constant in the component's code
```

`plan(tenant_id)` returns `tenant_id`, `tools` (the generated Tool API definitions) and `blueprint`, all of the revision applied now. It is asked at every call.

## What to call, in this order

| When | Call | Pass |
|---|---|---|
| A segment is shown | `member_count(person, segment_id, people)`, `members(...)` | `people`: every member, found by code, as `Record`. The guard cuts the list to the person's scope |
| The recipient list is frozen | `Campaign(tenant_id, segments, recipients)` | `segments`: a copy of every whole segment the campaign uses, taken at that moment. Keep it with the list |
| The list or the reach is shown | `recipients(person, campaign)`, `reach(person, campaign)` | the campaign as frozen |
| Somebody approves, and again when the send is released | `check_approval(person, campaign)` | the approver |
| Right before the send, on the approved content | `check_email(content, themes)`; for a message without colours `check_template(content)` | `content`: every text that goes out (template variant, subjects of an A/B test, sender name, footer), before anything is filled in, with each saved block put in. `themes`: the resolved `text`, `surface` and `background` this email is drawn with, for `light` and `dark` |

- `person` is the verified `Principal`, never built from a request.
- A `Record` carries the owner and the places the record has now: read them again at every call. Names come through the ordinary record read, which hides fields; leave `title` empty.
- Label a count as the people this person may see.

## What the guards hold to

- One role of the person is named in the segment's `visibleToRoles` and reads its record type; an empty list means nobody. Roles with different scopes are never added up. An unknown segment, a broken one and one that is not shared answer alike.
- A frozen list opens for a role that the segment named at the freeze and names now.
- An approver's role covers the whole company, so an approver sees every recipient, and a refusal tells nothing about the list. A segment that changed since the freeze (all but its name) needs a new list.
- A placeholder is `{{name}}`, letter for letter one of the list. Any other brace, the forms of other mail tools (`*|NAME|*`, `[[name]]`, `<% %>`, `%name%`) and all of them written in codes stop the send.

## What they do not do

- They do not replace the approval itself (a person, another one than the sender, step-up, bound to list, content and time), consent, or the connector's own checks.
- They do not look for `[first name]` or `$name`, and not at what is filled in. A known placeholder in the host of a link is refused by the Blueprint schema, not here.
- The fields a filter reads are judged by the validator (`BP-MOD-006`) for the roles the segment names, not for the person's other roles.
- The Arabic texts are not yet read by a native speaker.

Tests: `python3 -m pytest services/blueprint/tests/marketing_guards -q`.
