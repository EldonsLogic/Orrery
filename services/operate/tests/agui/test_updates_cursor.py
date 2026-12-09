"""OPR-027: the cursor is opaque and per tenant, so the feed's sequence is never visible to a client."""
import pytest

from agui import cursor as cur_mod

from conftest import make  # noqa: F401  (make is a fixture)
from test_updates import KEY, FakeFeed, cfg_for, collect, note, notes, updates

BIND = ["u_1", ["inbox"], ["sales"]]


def test_round_trip_and_fixed_length_for_any_sequence():
    seqs = (0, 1, 7, 10 ** 30 - 1)
    tokens = [cur_mod.seal(KEY, "t_acme", BIND, s, 1000) for s in seqs]
    assert len({len(t) for t in tokens}) == 1  # the length does not hint at the size of the sequence
    assert [cur_mod.unseal(KEY, "t_acme", BIND, t) for t in tokens] == [(s, 1000) for s in seqs]


def test_same_position_never_gives_the_same_token():
    a, b = (cur_mod.seal(KEY, "t_acme", BIND, 5, 1000) for _ in range(2))
    assert a != b and cur_mod.unseal(KEY, "t_acme", BIND, a) == cur_mod.unseal(KEY, "t_acme", BIND, b)


@pytest.mark.parametrize("tenant,bind,key", [
    ("t_other", BIND, KEY), ("t_acme", ["u_2", ["inbox"], ["sales"]], KEY),
    ("t_acme", ["u_1", ["board"], ["sales"]], KEY), ("t_acme", ["u_1", ["inbox"], ["hr", "sales"]], KEY),
    ("t_acme", BIND, b"z" * 32)])
def test_bound_to_tenant_subject_surfaces_roles_and_key(tenant, bind, key):
    token = cur_mod.seal(KEY, "t_acme", BIND, 5, 1000)
    assert cur_mod.unseal(key, tenant, bind, token) is None


def test_any_changed_character_is_refused():
    token = cur_mod.seal(KEY, "t_acme", BIND, 5, 1000)
    for i in range(len(token)):
        bad = token[:i] + ("A" if token[i] != "A" else "B") + token[i + 1:]
        assert cur_mod.unseal(KEY, "t_acme", BIND, bad) is None, i


@pytest.mark.parametrize("bad", ["", "5", "5.1000." + "0" * 32, "c1.", "c1." + "!" * 67, "c1." + "A" * 68,
                                 "c1." + "A" * 66 + "é", None, 5])
def test_malformed_tokens_are_refused(bad):
    assert cur_mod.unseal(KEY, "t_acme", BIND, bad) is None


def test_the_wire_cursor_does_not_show_the_sequence(make):
    deps, _ = make()
    big = 987654321012345
    item = note(big, ref_id="thr_a", id="na")
    evs, raw = collect(updates(deps, FakeFeed([item])))
    assert str(big) not in raw
    token = notes(evs)[0]["cursor"]
    assert token.startswith("c1.") and token.count(".") == 1
    res = updates(deps, FakeFeed([item]), data={"surfaces": ["inbox", "board", "hr"], "cursor": token})
    assert res.status == 200 and notes(collect(res)[0]) == []  # resumed past it


# -- review of 3850e72, items 3 and 4 -----------------------------------------------------------------------------
KNOWN = "c1.AAECAwQFBgcICQoLDA0OD3VgzUPmVkxdo2StnkfzHF_VPJIqymnZm6U4PrAOxm54WNA"  # fixed nonce 00..0f


def test_known_answer_pins_the_format(monkeypatch):
    """A change of labels, layout or lengths breaks every live cursor; this test makes such a change visible."""
    monkeypatch.setattr(cur_mod.secrets, "token_bytes", lambda n: bytes(range(n)))
    assert cur_mod.seal(KEY, "t_acme", BIND, 123456789, 1700000000) == KNOWN
    assert cur_mod.unseal(KEY, "t_acme", BIND, KNOWN) == (123456789, 1700000000)


def test_a_trailing_newline_is_refused_by_the_pattern():
    token = cur_mod.seal(KEY, "t_acme", BIND, 5, 1000)
    assert cur_mod.PATTERN.match(token) and not cur_mod.PATTERN.match(token + "\n")


def test_the_plaintext_fits_one_keystream_block():
    assert cur_mod._PLAIN <= 32  # cursor.py refuses to import otherwise; zip would truncate silently


def _marked_seal(monkeypatch, bad_calls):
    """The first `bad_calls` seals return a well-formed token that happens to spell an engine word."""
    from agui import cursor, events as ev

    token = "c1.tabA" + "A" * (cursor._ENCODED - 4)
    assert cursor.PATTERN.match(token) and ev.ENGINE_MARKERS.search(token)
    real, calls = cursor.seal, []

    def seal(*a):
        calls.append(1)
        return token if len(calls) <= bad_calls else real(*a)

    monkeypatch.setattr(cursor, "seal", seal)
    return calls


@pytest.mark.parametrize("items,name", [([], "live.ping"), ([1], "notification.new")])
def test_a_random_cursor_that_spells_an_engine_word_is_sealed_again(make, monkeypatch, items, name):
    deps, store = make()
    _marked_seal(monkeypatch, bad_calls=1)
    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(i) for i in items])), polls=1))
    assert [e["name"] for e in evs if e.get("name") == name] == [name]
    assert "tabA" not in raw
    assert [e for e in store.read("t_acme") if e["type"] == "permission.denied"] == []


def test_resealing_is_bounded_and_the_wire_gate_still_applies(make, monkeypatch):
    deps, store = make()
    calls = _marked_seal(monkeypatch, bad_calls=10 ** 9)
    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)])), polls=1))
    assert evs[-1]["type"] == "RUN_FINISHED" and "tabA" not in raw
    assert len(calls) <= 20
    assert [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"] \
        == ["engine_marker"]
