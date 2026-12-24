"""BPL-017 review, finding M1: the store refuses a weak, malformed or missing sealing key when it is built.
Every approval, and so the drafting gate, rests on this key: a host that passes a bad one must not start. Written first."""
import pytest
from cr_support import AGENT, CLERK, REVIEWER, T0, T1, T2, T3, ask, build, gap, good_draft

from component_request import RequestError, codes

GOOD = b"g" * 32
ODD = b"odd-secret-value"                                   # 16 bytes; no error message may show it


def refused(match, **kw):
    kw.setdefault("integrity_key", None)
    with pytest.raises(ValueError, match=match) as e:
        build(good_draft(), **kw)
    shown = f"{e.value!r} {e.value.__cause__!r}"
    assert "odd-secret" not in shown and "ggg" not in shown and "xxx" not in shown
    return e.value


@pytest.mark.parametrize("key", [b"", b"k", ODD, b"x" * 31, "x" * 32, "", bytearray(b"x" * 32), 0, False, 32, [b"x" * 32]])
def test_a_weak_single_key_is_refused(key):
    refused("at least 32 bytes", integrity_key=key)


@pytest.mark.parametrize("ring", [{"k1": b""}, {"k1": None}, {"k1": ODD}, {"k1": b"x" * 31}, {"k1": "x" * 32},
                                  {"old": b"", "new": GOOD}, {"new": GOOD, "old": ODD}])
def test_one_weak_key_in_the_ring_is_refused_even_when_it_is_not_the_active_one(ring):
    refused("at least 32 bytes", integrity_keys=ring)
    refused("at least 32 bytes", integrity_keys=ring, key_id=next(k for k in ring))


@pytest.mark.parametrize("key", [b"", ODD])
def test_a_weak_single_key_is_not_hidden_by_a_good_ring_with_the_same_id(key):
    refused("at least 32 bytes", integrity_key=key, integrity_keys={"k1": GOOD})


@pytest.mark.parametrize("kid", ["", None, 1, b"k1", ("k1",)])
def test_an_empty_or_non_text_key_id_in_the_ring_is_refused(kid):
    refused("non-empty text id", integrity_keys={kid: GOOD})
    refused("non-empty text id", integrity_keys={"k1": GOOD, kid: GOOD}, key_id="k1")


@pytest.mark.parametrize("ring", [{}, [], (), "", b"", 0, False, [("k1", GOOD)]])
@pytest.mark.parametrize("single", [None, GOOD])
def test_an_empty_or_malformed_key_ring_is_refused(ring, single):
    refused("at least one key", integrity_keys=ring, integrity_key=single)


@pytest.mark.parametrize("kid", ["", "k9", 1, b"k1", ["k1"], False])
def test_an_active_key_id_that_names_no_key_is_refused(kid):
    refused("key_id is not among", integrity_keys={"k1": GOOD}, key_id=kid)
    refused("key_id is not among", integrity_key=GOOD, key_id=kid)


@pytest.mark.parametrize("kid", ["", "k1"])
def test_an_active_key_id_with_no_key_at_all_is_refused(kid):
    """The host names a key but its lookup gave nothing: this must not start as a store without a key."""
    refused("key_id is not among", key_id=kid)


# ---- a real start still works ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("kw,active", [
    ({"integrity_key": GOOD}, "k1"), ({"integrity_key": GOOD, "key_id": "k1"}, "k1"),
    ({"integrity_keys": {"2026-a": GOOD}}, "2026-a"),
    ({"integrity_keys": {"old": b"o" * 32, "new": b"n" * 64}}, "new"),
    ({"integrity_keys": {"old": b"o" * 32, "new": b"n" * 64}, "key_id": "old"}, "old")])
def test_a_store_with_proper_keys_approves_and_reads_back(kw, active):
    s, _ = build(good_draft(), **{"integrity_key": None, **kw})
    rid = ask(s, gap(), T0)["request"]["id"]
    s.draft(rid, T1, AGENT)
    s.submit_for_review(rid, T2, CLERK)
    assert s.approve(rid, REVIEWER, T3)["status"] == "approved"
    assert s.get(rid)["key_id"] == active and s.invalid() == []


def test_the_ring_is_copied_so_a_later_change_by_the_host_code_adds_no_key():
    ring = {"k1": GOOD}
    s, _ = build(good_draft(), integrity_key=None, integrity_keys=ring)
    ring["k2"] = b""
    assert set(s._keys) == {"k1"}


def test_a_store_with_no_key_still_starts_and_trusts_no_approval():
    s, _ = build(good_draft(), integrity_key=None)
    rid = ask(s, gap(), T0)["request"]["id"]
    s.draft(rid, T1, AGENT)
    s.submit_for_review(rid, T2, CLERK)
    with pytest.raises(RequestError) as e:
        s.approve(rid, REVIEWER, T3)
    assert e.value.code == codes.INTEGRITY
