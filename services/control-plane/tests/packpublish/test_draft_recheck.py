"""CMP-047: a draft is checked again as if nobody had made it. Every rule of `draft` holds for a draft that somebody put
together by hand with right digests, at a market's first publication too. Fictional data."""
import dataclasses
import json

import pytest
from pp_support import ACC, EDITS, FDR, World

from packpublish import Actor, PublishError
from packpublish.canon import canonical, content_digest, diff, digest, parse_files


def by_hand(d, **fields):
    """Draft `d` with other `fields`, the true list of changes unless one is given, and every digest right again."""
    d = dataclasses.replace(d, **fields)
    if "changes" not in fields:
        d = dataclasses.replace(d, changes=tuple(diff(parse_files(d.base_files), parse_files(d.files),
                                                      {"formats.numberSystem"})))
    d = dataclasses.replace(d, content_digest=content_digest(d.country, d.pack_id, d.version, d.files),
                            diff_digest=digest(canonical(list(d.changes))))
    return dataclasses.replace(d, statement_digest=digest(canonical({
        "packId": d.pack_id, "version": d.version, "contentDigest": d.content_digest, "diffDigest": d.diff_digest,
        "changeKind": d.change_kind})))


def files(d, name="pack.json", **change):
    """The files of `d`, with other top-level fields in one of them."""
    return {**d.files, name: canonical({**json.loads(d.files[name]), **change}) + b"\n"}


def versioned(d, version):
    return {"version": version, "files": {**files(d, version=version), "manifest.json": files(
        d, "manifest.json", version=version)["manifest.json"]}}


def twice(d):
    """`tax` stands in the file twice: one reader takes the first, another one the last."""
    raw = d.files["pack.json"].replace(b'"tax":', b'"tax":{"codes":[],"roundingRule":"down"},"tax":')
    return {**d.files, "pack.json": raw}


REF = {"id": "evidence:sa:0.2.0:01", "sha256": "sha256:" + "ab" * 32}
BY_HAND = {
    "other digits in the version": lambda d: versioned(d, "0.1\u0660.0"),
    "full-width digits in the version": lambda d: versioned(d, "0.1\uff10.0"),
    "no release version": lambda d: versioned(d, "0.2.0-rc.1"),
    "a version below its base": lambda d: versioned(d, "0.0.9"),
    "the version of its base": lambda d: versioned(d, "0.1.0"),
    "another version in the manifest": lambda d: {"files": files(d, "manifest.json", version="0.9.0")},
    "an unknown change kind": lambda d: {"change_kind": "later"},
    "urgent without a review": lambda d: {"change_kind": "urgent"},
    "urgent with a review that is no reference": lambda d: {"change_kind": "urgent", "review_ref": "a b"},
    "a review without urgent": lambda d: {"review_ref": "review:sa:1"},
    "no evidence": lambda d: {"evidence_refs": ()},
    "the same evidence twice": lambda d: {"evidence_refs": (REF, dict(REF))},
    "evidence without a digest": lambda d: {"evidence_refs": ({"id": REF["id"]},)},
    "evidence that is no list": lambda d: {"evidence_refs": None},
    "a field that stands in a file twice": lambda d: {"files": twice(d)},
    "a file in another form": lambda d: {"files": {**d.files, "pack.json": d.files["pack.json"] + b" "}},
    "a file that its base does not have": lambda d: {"files": {**d.files, "strings.json": b"{}\n"}},
    "without a file that its base has": lambda d: {
        "base_files": {**d.base_files, "strings.json": b"{}\n"},
        "base_digest": content_digest("SA", "sa", "0.1.0", {**d.base_files, "strings.json": b"{}\n"})},
    "another component than its base": lambda d: {"component_id": "country.xx", "files": files(d, componentId="country.xx")},
    "a change that the list hides": lambda d: {"changes": d.changes[:1]},
    "no change listed": lambda d: {"changes": ()},
    "another value before the change": lambda d: {"changes": ({**d.changes[0], "before": "arab"}, *d.changes[1:])},
    "a tax change listed as a product choice": lambda d: {
        "changes": tuple({**c, "class": "product_choice"} for c in d.changes)},
    "another base version": lambda d: {"base_version": "0.1.5"},
    "another base content": lambda d: {"base_digest": "sha256:" + "0" * 64},
}


@pytest.mark.parametrize("what", BY_HAND)
def test_a_draft_made_by_hand_is_refused_where_the_constructor_would_not_make_it(what):
    w = World()
    d = by_hand(w.draft(), **BY_HAND[what](w.draft()))
    for call in (lambda: w.sign(d, ACC, "market_accountant"),
                 lambda: w.pub.publish("req-1", d, [], Actor(FDR, "tok:1"))):
        with pytest.raises(PublishError) as e:
            call()
        assert e.value.code == "PP-020"
    assert w.store.indexes == {} and w.audit.entries == {}


def test_a_draft_of_another_class_is_refused():
    """It could answer every comparison with yes."""
    w = World()

    class Yes(type(w.draft())):
        def __eq__(self, other):
            return True

    d = w.draft()
    with pytest.raises(PublishError) as e:
        w.sign(Yes(**{f.name: getattr(d, f.name) for f in dataclasses.fields(d)}), ACC, "market_accountant")
    assert e.value.code == "PP-020"


def test_a_true_draft_still_goes_through_first_and_later():
    w = World()
    d, r = w.publish(by_hand(w.draft()))
    later = w.draft(base=w.last_files, version="0.3.0", edits=EDITS[:1], change_kind="urgent", review_ref="review:sa:1")
    _, r = w.publish(later, rid="req-2")
    assert [e["version"] for e in r["index"]["published"]] == ["0.2.0", "0.3.0"]
