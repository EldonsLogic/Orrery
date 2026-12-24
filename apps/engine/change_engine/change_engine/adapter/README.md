# Engine adapter: property changes the engine holds

BPL-033 slice 2 (Eldon's D21 on #917, D2 on #916). A `field.set_property` or `relation.set_property` step is either
written on the engine and read back, or refused at plan with a stable code before anything is written. No step answers
"applied" with nothing written. The list lives in `frappe_backend.py` (`WRITTEN_PROPERTIES`, `HELD_ONLY_PROPERTIES`,
`UNSET_VALUES`); `tests/test_bpl_033_slice2_phantom_steps.py` walks every property the Blueprint schema allows and fails
when one is accepted at plan and leaves the engine unchanged, or when its rollback does not put it back.

| Path | Field | Relation | Why |
|---|---|---|---|
| `/labels` | written (refused when only the Arabic label changes) | same | the English label, the one label the engine holds (as `field.add` writes it) |
| `/labels/en` | written | written | the engine label |
| `/labels/ar` (and any other locale) | refused | refused | the engine holds one label; writing Arabic there replaced the English one |
| `/required` | written | written | `reqd`; unset writes 0 when the field was created mandatory |
| `/readOnly` | written | not a relation property | `read_only`; unset writes 0 |
| `/default` | written | not a relation property | `default`; unset writes empty when the field was created with one |
| `/options` | written (not on a link field, see the plan check) | refused | `options`; unset writes empty |
| `/unique` | only when the engine already holds the value, else refused at plan (`unique_or_index`) | not a relation property | constraint DDL is deployed nowhere (Q-603) |
| `/indexed` | refused (not a Blueprint field property: the SEC-022 allow-list in `engine.py` refuses it before the backend is asked) | not a relation property | the backend's held-only check for it is never reached |
| `/type` | refused, unless the engine field already holds the target type (then passes and writes nothing, see below) | not a relation property | a column type change; no undo restores the data exactly |
| `/precision`, `/maxLength` | refused | not a relation property | column changes |
| `/min`, `/max`, `/computed` | refused | not a relation property | the engine has no place for them (and no generated code) |
| `/target` | refused | refused | retargets stored links |
| `/visibleToRoles` | refused | not a relation property | rights go through `role.upsert` only |
| `/onDelete` | not a field property | refused | the engine has no delete rule on a link field |
| `/cardinality`, `/kind` | not a field property | refused | one link field cannot become another kind of relation |
| `/id` | refused | refused | the engine field name cannot be renamed |

Every refusal above is `unsupported_value_type` (except `/unique`: `unique_or_index`). `WRITTEN_PROPERTIES` also lists
`/hidden`, `/description` and `/label` for older callers, but they are not Blueprint field properties: the SEC-022
allow-list refuses them at plan, so they never reach apply. A property that is written is still refused when it is
unset or set from nothing and the engine cannot unset it (its undo would fail and lock the site after a later failing
step). An unset is one write or one delete, never both: when the field's own row (Custom Field, or the DocField of a
type the adapter made) holds the unset value the property setter is removed, otherwise the unset value is written as the
setter through the guarded writer; a row that cannot be read is refused before any write.

**A refused property the engine already holds** (fix round 1 of #938; the coordinator's choice under the partner's
delegation, for Eldon's line-by-line read): a `field.set_property` of `/type` passes, and writes nothing, when the engine
field's type is exactly the one this backend makes for the target type, with no options (a Select or Link target never
counts). `string` and `email` are both a Data field with no options, so a `/type` between them passes and writes nothing.
`/precision`, `/maxLength` and `/target` also have an engine value (`precision`, `length`, a link's `options`) but are
not extended in this round: they stay refused. It is read on the engine at plan, at readiness and on execute. This lets an older site, whose backend answered
applied to a type change and wrote nothing, roll that artifact back: the record follows the engine. Another type on the
engine, a missing field or any other refused property stays refused. Such a step wrote nothing, so if a later step fails
its undo puts back the record alone (the export-hash compare still checks the record came back); the same holds for a
held `/unique`.

Two more rules, read on the engine at plan, at the readiness check and on execute:

- **Only fields the adapter placed.** A property change or a removal (`field.quarantine`, `relation.quarantine`: they
  write `hidden` and `reqd`) needs a field the engine holds (`unsupported_value_type` otherwise) that this adapter placed
  (`protected_subject` otherwise): a field of a type it made, or the Custom Field the engine holds now when the guarded
  field writer created it for this site: an `APPLIED` audit row of a `dep_cf_` deployment (read under the site's identity
  and the older host-name alias; prefix, status, site, type and field checked with exact case in Python) finalized no
  earlier than that Custom Field's `creation`. A field deleted and made again by hand is created later, so it is not
  ours; a Custom Field with no readable creation time is not either. An `entity.add` on an existing type creates its
  fields through the same writer, so its entity-field journal is no proof of its own (it holds no time). A `field.add` or
  `relation.add` whose field the engine already holds is a restore, so it needs the same. A field placed by hand or
  shipped with the engine is never changed. Both times are taken to UTC first: `creation` from the site's time zone
  (System Settings), `NOW(6)` by the database session's offset from UTC read now; an unknown zone or an unreadable offset
  is not placed. Limit: a row finalized under another daylight-saving offset (Egypt) is off by that hour.
- **No undo the engine would refuse.** `field.quarantine` of a field, and `entity.quarantine` of a mapped entity with a
  field, whose type has no engine type (an older site took `/type` = `attachment` and wrote nothing) are refused at plan,
  judged on the record's element.
