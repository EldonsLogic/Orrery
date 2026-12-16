"""OPR-021, Q-108: the four generator behaviours Eldon confirmed, pinned. Reserved and forbidden field names refuse
(test_toolapi.py), chat-disabled roles get no tools (test_toolapi.py test_roles_map); here: propose_change stays
scalar-only, and every transition guard in the generator fixtures names a real field (the old fixture guard on
`outstanding_amount` named a non-field; that defect is gone and must not come back)."""
import pytest

from toolapi import generate_tool_api


def _guard_names(entity):
    fields = {f.get("id") for f in entity.get("fields") or []}
    rels = {r.get("id"): r for r in entity.get("relations") or []}
    return fields, rels


@pytest.mark.parametrize("which", ["bp", "mini"])
def test_every_fixture_guard_names_a_field(which, request):
    blueprint = request.getfixturevalue(which)
    ents = {e["id"]: e for e in blueprint["entities"]}
    seen = 0
    for w in blueprint.get("workflows") or []:
        fields, rels = _guard_names(ents[w["entity"]])
        for t in w.get("transitions") or []:
            for g in t.get("guards") or []:
                seen += 1
                head, _, tail = g["field"].partition(".")
                if tail:  # relation.field through one of the entity's relations (blueprint validator rule)
                    assert head in rels, (w["entity"], t["id"], g)
                    target = ents[rels[head]["target"]]
                    assert tail in _guard_names(target)[0], (w["entity"], t["id"], g)
                else:
                    assert head in fields, (w["entity"], t["id"], g)
    assert seen, "fixture has no guards; the check would prove nothing"


def test_propose_change_values_are_scalar_only(bp):
    res = generate_tool_api(bp)
    t = next(t for t in res.tools if t["name"] == "blueprint.propose_change")
    value = t["input_schema"]["properties"]["operations"]["items"]["properties"]["value"]
    assert value == {"type": ["string", "number", "boolean", "null"]}
