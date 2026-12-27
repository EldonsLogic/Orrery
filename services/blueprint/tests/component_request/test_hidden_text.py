"""BPL-017: no text of a request holds a character that the approvers do not see, whichever way it came in. Written first."""
import copy
import json

import pytest

import cr_support as CR
from component_request import Actor, ComponentRequests, RequestError, codes
from component_request.text import hidden

RID = CR.RID
# one of each kind: a selector, one of the reserved ranges, a joiner, a filler, a blank glyph, a format sign, a space
UNSEEN = ["\ufe0f", "\U000e0101", "\u034f", "\u3164", "\u2800", "\u200b", "\u00a0"]


def holds(record):
    """Whether any text or key of the record holds one."""
    return hidden(json.dumps(record, ensure_ascii=False))


def places(node, path=()):
    """The path of every text in a draft, and of every key."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield (*path, k), True
            yield from places(v, (*path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from places(v, (*path, i))
    elif isinstance(node, str):
        yield path, False


def spoil(draft, path, c, is_key=False):
    """The same draft with `c` inside the text (or the key) at `path`."""
    d = copy.deepcopy(draft)
    *way, last = path
    node = d
    for k in way:
        node = node[k]
    if is_key:
        node[last[:2] + c + last[2:]] = node.pop(last)
    else:
        node[last] = node[last][:2] + c + node[last][2:]
    return d


def stored(s, path=("manifest", "description"), c="\U000e0101"):
    """Such a text in a record that is stored already, by a writer who holds the key: everything else fits."""
    def fn(r):
        r["draft"] = spoil(r["draft"], path, c)
        r["draft_digest"] = s._draft_digest(r, r["draft"])
        for a in r["approvals"]:
            a["draft_digest"] = r["draft_digest"]
    CR.forge(s, RID, fn, reseal=True)
    return s.get(RID)


def asked(result=None):
    s, drafter = CR.build(result)
    CR.ask(s, CR.gap(), CR.T0)
    return s, drafter


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_no_text_of_a_draft_comes_in_with_a_character_nobody_sees(c):
    for path, is_key in places(CR.good_draft()):
        s, _ = asked(spoil(CR.good_draft(), path, c, is_key))
        out = s.draft(RID, CR.T1, CR.AGENT)
        why = codes.MALFORMED_DRAFT if is_key and len(path) == 1 else codes.HOSTILE_DRAFT      # the outer shape comes first
        assert (out["status"], out["history"][-1]["code"], out["draft"]) == ("requested", why, None), (path, is_key)
        assert not holds(out)


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_a_whole_record_is_read_keys_too(c):
    for node in ("a" + c, {"k": ["x", {"y": "a" + c}]}, {"k": [{"a" + c: 1}]}, ("x", "a" + c)):
        assert hidden(node), node
    assert not hidden({"k": ["x", 1, None, True, {"y": "z"}]})


@pytest.mark.parametrize("text", ["زيارة ⚠️ مهمّة", "Visit ✅ list", "قَائِمَةُ الزيارات"])
def test_ordinary_texts_still_come_in(text):
    s, _ = asked(spoil(CR.good_draft(), ("manifest", "name", "ar"), f" {text} "))
    assert s.draft(RID, CR.T1, CR.AGENT)["status"] == "drafted"


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_a_stored_draft_with_such_a_text_is_not_submitted_and_not_changed(c):
    s, _ = asked()
    s.draft(RID, CR.T1, CR.AGENT)
    before = stored(s, c=c)
    with pytest.raises(RequestError) as e:
        s.submit_for_review(RID, CR.T2, CR.CLERK)
    assert e.value.code == codes.HOSTILE_DRAFT and s.get(RID) == before


@pytest.mark.parametrize("path", [("manifest", "name", "en"), ("manifest", "name", "ar"), ("manifest", "description"),
                                  ("spec", "capabilities", 0, "summary"), ("generalisation", "rationale")], ids=lambda p: p[-1])
@pytest.mark.parametrize("given", [0, 1])
def test_a_stored_draft_with_such_a_text_is_not_approved_and_can_be_drafted_anew(given, path):
    s, _ = asked()
    s.draft(RID, CR.T1, CR.AGENT)
    s.submit_for_review(RID, CR.T2, CR.CLERK)
    if given:
        s.approve(RID, CR.SECOND, CR.T3)
    before = stored(s, path)
    with pytest.raises(RequestError) as e:
        s.approve(RID, CR.REVIEWER, CR.T3)
    assert e.value.code == codes.HOSTILE_DRAFT and "open it again" in e.value.message and s.get(RID) == before
    s.reject(RID, CR.REVIEWER, CR.T3, "quality")                                # the way on: a person sends it back
    out = s.reopen(RID, CR.REVIEWER, CR.T3)
    assert out["draft"] is None and not holds(out)
    assert s.draft(RID, CR.T3, CR.AGENT)["status"] == "drafted"


def test_an_approved_draft_with_such_a_text_can_be_withdrawn_and_drafted_anew():
    s, _ = asked()
    s.draft(RID, CR.T1, CR.AGENT)
    s.submit_for_review(RID, CR.T2, CR.CLERK)
    CR.approve(s, RID, CR.T3)
    stored(s)
    s.withdraw(RID, CR.REVIEWER, CR.T3, "mistake")
    assert not holds(s.reopen(RID, CR.REVIEWER, CR.T3)) and s.draft(RID, CR.T3, CR.AGENT)["status"] == "drafted"


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_a_stored_need_with_such_a_text_is_refused_before_the_model_is_asked(c):
    s, drafter = asked()
    CR.forge(s, RID, lambda r: r["need"].update(ref="visit" + c + "_checklist"), reseal=True)
    out = s.draft(RID, CR.T1, CR.AGENT)
    assert drafter.briefs == [] and (out["status"], out["refusal"]["code"]) == ("refused", codes.UNCLASSIFIED)
    assert out["history"][-1]["detail"]["why"] == "not_a_plain_id"


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_nothing_that_is_asked_for_brings_one_in(c):
    """`intake` is the one entrance for a need: the gap analysis and the studio both call it. It keeps ids of a fixed form."""
    good = CR.gap()
    asks = [CR.gap(ref="visit" + c + "_checklist"), dict(good, note=c, labels={"en": "a" + c}), dict(good, reason_codes=["no" + c]),
            dict(good, evidence=[{"kind": "blueprint", "id": "/entities/13" + c}, {"kind": "x" + c, "id": "y"}])]
    for g in asks:
        s, drafter = CR.build()
        out = CR.ask(s, g, CR.T0, session="session" + c)["request"]
        assert not holds(out) and (g["ref"] == good["ref"] or out["status"] == "refused")
    for g in (dict(good, kind="entity" + c), dict(good, kind_hint="configurable" + c), dict(good, request_key=c * 16)):
        with pytest.raises(RequestError):
            CR.ask(CR.build()[0], g, CR.T0)
    with pytest.raises(RequestError):
        CR.ask(CR.build()[0], good, CR.T0, subject="discovery" + c)


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
def test_nobody_who_acts_on_a_request_brings_one_in(c):
    s, _ = asked()
    odd = Actor("human", "founder-b" + c, ("component_reviewer",), True)
    with pytest.raises(RequestError):
        s.draft(RID, CR.T1, odd)
    s.draft(RID, CR.T1, CR.AGENT)
    for act in (lambda: s.submit_for_review(RID, CR.T2, odd), lambda: s.attest_generalisable(RID, odd, CR.T2)):
        with pytest.raises(RequestError):
            act()
    s.submit_for_review(RID, CR.T2, CR.CLERK)
    for act in (lambda: s.approve(RID, odd, CR.T3), lambda: s.reject(RID, CR.REVIEWER, CR.T3, "quality" + c)):
        with pytest.raises(RequestError):
            act()
    CR.approve(s, RID, CR.T3)
    for act in (lambda: s.withdraw(RID, odd, CR.T3, "mistake"), lambda: s.withdraw(RID, CR.REVIEWER, CR.T3, "mistake" + c)):
        with pytest.raises(RequestError):
            act()
    s.withdraw(RID, CR.REVIEWER, CR.T3, "mistake")
    with pytest.raises(RequestError):
        s.reopen(RID, odd, CR.T3)
    assert not holds(s.get(RID))


@pytest.mark.parametrize("c", UNSEEN, ids=ascii)
@pytest.mark.parametrize("setting", [lambda c: {"owner_github": "example" + c}, lambda c: {"licence_spdx": "LicenseRef-x" + c},
                                     lambda c: {"engine": {"adapter": "change_engine", "engineRange": ">=0.1.0" + c}}],
                         ids=["owner", "licence", "engine"])
def test_the_host_cannot_set_one_in_the_fields_that_every_draft_gets(setting, c):
    with pytest.raises(ValueError, match="nobody sees"):
        ComponentRequests(CR.FakeDrafter(), CR.FakeLibrary(), **{"owner_github": "example-owner", **setting(c)})
