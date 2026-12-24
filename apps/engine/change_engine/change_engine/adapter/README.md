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
| `/unique`, `/indexed` | only when the engine already holds the value, else refused at plan | refused | constraint DDL is deployed nowhere (Q-603) |
| `/type` | refused | not a relation property | a column type change; no undo restores the data exactly |
| `/precision`, `/maxLength` | refused | not a relation property | column changes |
| `/min`, `/max`, `/computed` | refused | not a relation property | the engine has no place for them (and no generated code) |
| `/target` | refused | refused | retargets stored links |
| `/visibleToRoles` | refused | not a relation property | rights go through `role.upsert` only |
| `/onDelete` | not a field property | refused | the engine has no delete rule on a link field |
| `/cardinality`, `/kind` | not a field property | refused | one link field cannot become another kind of relation |
| `/id` | refused | refused | the engine field name cannot be renamed |

Every refusal above is `unsupported_value_type` (except `/unique`, `/indexed`: `unique_or_index`). A property that is
written is still refused when it is unset or set from nothing and the engine cannot unset it (its undo would fail and
lock the site after a later failing step).

Two more rules, read on the engine at plan, at the readiness check and on execute:

- **Only fields the adapter placed.** A property change or a removal (`field.quarantine`, `relation.quarantine`: they
  write `hidden` and `reqd`) needs a field the engine holds (`unsupported_value_type` otherwise) that this adapter placed
  (`protected_subject` otherwise): a field of a type it made, a field its `entity.add` created (the entity-field
  journal), or a field its guarded writer created for this site (an `APPLIED` audit row of a `dep_cf_` deployment, read
  under the site's identity and the older host-name alias). A `field.add` or `relation.add` whose field the engine already
  holds is a restore, so it needs the same. A field placed by hand or shipped with the engine is never changed.
- **No undo the engine would refuse.** `field.quarantine` of a field, and `entity.quarantine` of a mapped entity with a
  field, whose type has no engine type (an older site took `/type` = `attachment` and wrote nothing) are refused at plan,
  judged on the record's element.
