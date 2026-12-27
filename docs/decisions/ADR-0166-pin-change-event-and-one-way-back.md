# ADR-0166: The company's event for a changed pack version, and one way back for `rollback_pin` (CMP-047)

Status: Proposed
Owner: eldon
Approved by: pending. The partner's line-by-line read and the security review (RULES 42) on the PR of this record.

Plan ID: CMP-047.

## Context
- A country pack holds a market's tax rates and rules. Each company is pinned to one version of it. [ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) (section 5) asks for one event in the company's own stream when that version changes: `country_pack.pin_changed`, without the name or id of any staff member. Section 4 asks that it says when the version was published as an urgent change.
- The pin registry writes such an event since PR #1021. Its type was not in the event contract, so an event library that checks types skips the content. The urgent mark was missing, because the registry did not know it.
- Both founders decided that one company goes back to an older version without a schedule only with a founder's fresh sign-in for exactly that move ([Q-948](../open-questions.md)). `rollback_pin` of the publishing workflow still wrote a pin itself, without those checks. It even took the time of the sign-in from its caller.
- The pack loader needs one read of the pin side ([country-pack-store.md](../../contracts/country-pack-store.md) assumption 14). Only its shape was written down.

## Decision
1. **The event has a type and a closed list of fields.** `country_pack.pin_changed` is an audit type of the company in [events.md](../../contracts/events.md) 0.12.0. It says market, pack, both versions, where the version comes from, the kind of change, the number of the pin and the site class. For a signed version it adds the content digest, the publish id, the index number, the id of the key that signed its publish record (`kid`, ADR-0071 section 5) and the marks below. For a roll-back it adds the approval reference. Any other field is refused, so the event has no field for a staff id, a reason or a sign-in. The schema checks each value by itself and the rules between the fields; it cannot judge two things. `approval_ref` is a reference that a founder chooses, and only its form is checked: no name belongs in it, and the screen that takes it says so. And a draft for a production company, or a roll-back to a higher version, would pass the schema: the registry alone refuses those, before an event exists.
2. **`urgent` says how the version now on the pin was published.** The registry reads it, and `kid`, live from the publish record of exactly that market, pack, version, content and publish id. When the record is missing, cannot be read, or says something else, no pin moves. `follow_up_open` comes from the newest signed index, as before. An index that lists an open follow-up for a version that was not urgent is a contradiction, and no pin moves.
3. **`emergency` says how the company went back.** It is true for a roll-back without a schedule (Q-948) and false for one that a schedule makes. An urgent version and an emergency roll-back are two different things, so they are two fields.
4. **One change, one event.** The event is written in the same transaction as the pin, or with the row when a draft is removed. The same request again writes neither a second time. The real store sends it from its outbox, adds the company's `sequence`, and may send it more than once: a reader keeps one per `event_id`.
5. **Only the pin registry writes a pin.** `rollback_pin` now asks `EmergencyRollback` (`packupgrade/emergency.py`) and returns its answer. Every rule there holds: a founder now, a sign-in of at most 300 seconds by the identity service's time, spent on exactly this company, market, both versions, reason and request, and used once. The caller must name the version that the company leaves. The publisher's store has no call for pins any more. A publisher that was not given this way refuses.
6. **The loader's read.** `PinSource` (`packupgrade/pinsource.py`) gives site class, pin, `minIndexSeq`, `indexDigest` and cohort, live and read only. It follows the registry row: after a draft was removed the company has no pin, although the store keeps the old record. Anything missing or contradictory raises, and the loader refuses. A pin must have every field that the pin contract asks for. The floor is empty only where the market has no floor row and the company no signed pin, because a draft also loads in a market that has no signed index yet. A floor row that is there but damaged gives nothing.

## Alternatives rejected
- One field `urgent` for both meanings: a normal version reached by an emergency roll-back would look like an urgent legal change.
- Take `urgent` from `followUpOpen` of the index: the mark would vanish when the review closes, although the version was urgent.
- Leave `urgent` out when the record cannot be read: a reader would take a missing mark for "not urgent".
- Repeat the checks of `EmergencyRollback` in `rollback_pin`: two copies of a security rule drift apart.
- Send the event after the pin was written: a crash between the two loses it.
- Reserve `country_pack` as an event domain: it is also a valid entity name, and reserving it would change how existing record types are read (as in events.md 0.2.0).

## Consequences
- Every signed move also reads the publish record. When that store does not answer, nothing moves, an emergency roll-back included. The pack files come from the same store and stop it already today. The loader needs that record too, so a company moved without it could not load the older version. The founder's sign-in is not spent, the runbook of CMP-054 says so to the person on duty, and `packupgrade/labels.json` has the sentence for the screen: what happened and what to do next.
- The event says to the company that an urgent or emergency change happened. What a screen shows of it is not decided here.
- [CMP-054](../PLAN.md) provides the real side: the record read (`PackFiles.get_record`, after its signature was checked), the outbox in the pin's transaction with a race test, and `EmergencyRollback` for the publishing workflow. Its row also has the call that raises `minIndexSeq` after each new index (ADR-0071 section 1.6): today a founder raises it, and nothing calls it by itself.
- CMP-044 connects the loader to `PinSource`.
- events.md goes from 0.10.0 to 0.12.0; 0.11.0 comes with PR #1098. 0.7.0 was kept for this record, but main reached 0.10.0 first, so 0.7.0 stays unused.

## Supersedes
None. It fills in ADR-0071 sections 4 and 5 and [ADR-0093](ADR-0093-tenant-upgrade-scheduling.md) section 6.
