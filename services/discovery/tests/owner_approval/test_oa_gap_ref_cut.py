"""DSC-032: a gap ref longer than the shown length is marked `cut`, never shortened silently, so two long refs that share
their first GAP_REF_CAP characters are told apart on the owner screen (the build state accepts refs up to 200)."""
from owner_approval.sections import GAP_REF_CAP, gaps_section


def _gap(refs):
    reqs = [{"id": f"report:{i}", "kind": "report", "ref": ref, "status": "uncovered", "match": None} for i, ref in enumerate(refs)]
    return {"requirements": reqs}


def test_long_refs_sharing_a_prefix_are_marked_cut():
    a, b = "x" * GAP_REF_CAP + "-a", "x" * GAP_REF_CAP + "-b"
    items = gaps_section(_gap([a, b]))["items"]
    assert [i["ref"] for i in items] == ["x" * GAP_REF_CAP] * 2
    assert all(i["cut"] is True for i in items)


def test_ref_at_the_cap_is_not_cut():
    items = gaps_section(_gap(["y" * GAP_REF_CAP, "short"]))["items"]
    assert [i["cut"] for i in items] == [False, False]
    assert items[0]["ref"] == "y" * GAP_REF_CAP


def test_missing_ref_is_empty_and_not_cut():
    gap = {"requirements": [{"id": "report:z", "kind": "report", "status": "uncovered", "match": None}]}
    item = gaps_section(gap)["items"][0]
    assert (item["ref"], item["cut"]) == ("", False)
