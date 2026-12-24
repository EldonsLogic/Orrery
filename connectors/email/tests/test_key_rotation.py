"""DSC-026: the address-hash key changes with an overlap (contract section 7, secrets-management S27)."""

import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import SendRefused, address_hash  # noqa: E402
from email_connector.key_rotation import rehash_suppressions, rows_per_version  # noqa: E402
from email_connector.suppression import record_lift  # noqa: E402
from test_send_gate import KEY, OTHER, T, base, confirm, refused, run  # noqa: E402
from test_unsubscribe import mailed, post  # noqa: E402

NEW = b"synthetic-second-key-not-a-secret"
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
ADDRESS = "ct_a@inbox.example.test"


def rotate(store, tenant=T):
    """What the platform's key job does: a second version is held, and new hashes use it."""
    store.hash_keys[tenant] = dict(store.hash_keys[tenant], key_v2=NEW)
    store.hash_key_current[tenant] = "key_v2"


def drop_old(store, tenant=T):
    store.hash_keys[tenant] = {"key_v2": NEW}


def again(store, n):
    return confirm(store, dict(base(), idempotencyKey="01JF000000000000000000001%d" % n))


def test_nobody_who_unsubscribed_is_mailed_before_during_or_after_the_change():
    s, token = mailed()
    post(s, token)
    refused("EML-005", s, again(s, 1))
    rotate(s)
    refused("EML-005", s, again(s, 2))  # the overlap: both versions are looked up
    assert rehash_suppressions(s, T) == {"moved": 1, "kept": 0}
    [entry] = s.suppressions
    assert (entry["addressHashKeyId"], entry["addressHash"]) == ("key_v2", address_hash(NEW, ADDRESS))
    refused("EML-005", s, again(s, 3))
    drop_old(s)
    refused("EML-005", s, again(s, 4))


def test_a_link_mailed_before_the_change_still_works_after_it():
    s, token = mailed()
    rotate(s)
    assert post(s, token)[0] == 200 and s.suppressions[0]["addressHashKeyId"] == "key_v1"
    assert rehash_suppressions(s, T) == {"moved": 1, "kept": 0}
    drop_old(s)
    refused("EML-005", s, again(s, 1))


def lifted(store):
    """The unsubscribed contact opts in again, and the lift is recorded."""
    [active] = store.suppressions
    stamp = (NOW + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    store.consents.append(dict(store.consents[0], id="cr_again", recordedAt=stamp, capturedAt=stamp))
    record_lift(store, T, {k: active[k] for k in ("tenantId", "addressHash", "addressHashKeyId", "contactRef", "reason", "scope")}
                | {"kind": "suppression_entry", "suppressionId": "sup_lift", "supersedes": active["suppressionId"],
                   "state": "lifted", "liftBasis": "contact_opt_in", "liftConsentRef": "cr_again", "liftedBy": "ct_a",
                   "providerSync": "pending"}, "ct_a", NOW + timedelta(hours=2))


def test_an_entry_and_its_lift_move_together_and_the_lift_still_counts():
    s, token = mailed()
    post(s, token)
    lifted(s)
    rotate(s)
    assert rehash_suppressions(s, T) == {"moved": 2, "kept": 0}
    assert {e["addressHash"] for e in s.suppressions} == {address_hash(NEW, ADDRESS)}
    send = confirm(s, dict(base(), idempotencyKey="01JF0000000000000000000011", consentRef="cr_again"))
    assert run(s, send)[0]["sent"] == ["ct_a"]


@pytest.mark.parametrize("change", ["address", "erased", "no_contact", "lift_mismatch", "version_gone"])
def test_an_entry_that_cannot_be_proved_keeps_its_version_whole(change):
    s, token = mailed()
    post(s, token)
    lifted(s)
    if change == "address":  # hashing the new address would suppress it and lose the old one
        s.contacts[(T, "ct_a")] = dict(s.contacts[(T, "ct_a")], address="moved@inbox.example.test")
    elif change == "erased":
        del s.contacts[(T, "ct_a")]
    elif change == "no_contact":
        for e in s.suppressions:
            e["contactRef"] = None
    elif change == "lift_mismatch":
        s.suppressions[1]["addressHash"] = address_hash(KEY, "other@inbox.example.test")
    rotate(s)
    if change == "version_gone":
        drop_old(s)
    before = copy.deepcopy(s.suppressions)
    assert rehash_suppressions(s, T) == {"moved": 0, "kept": 2} and s.suppressions == before
    assert rows_per_version(s, T)["key_v1"]["suppressions"] == 2


def test_the_old_address_stays_suppressed_when_the_contact_has_a_new_one():
    s, token = mailed()
    post(s, token)
    old = s.contacts[(T, "ct_a")]
    s.contacts[(T, "ct_a")] = dict(old, address="moved@inbox.example.test")
    rotate(s)
    rehash_suppressions(s, T)
    s.contacts[(T, "ct_a")] = old
    refused("EML-005", s, again(s, 1))


def test_an_entry_added_while_the_chain_moves_leaves_the_chain_for_the_next_run():
    s, token = mailed()
    post(s, token)
    rotate(s)
    read = s.rows

    def rows(table):
        found = read(table)
        if table == "suppressions" and len(s.suppressions) == 1:
            s.suppressions[0] = dict(s.suppressions[0], providerSync="synced")  # another job writes the row now
        return found
    s.rows = rows
    assert rehash_suppressions(s, T) == {"moved": 0, "kept": 1}
    s.rows = read
    assert s.suppressions[0]["providerSync"] == "synced"  # its write is not lost
    assert rehash_suppressions(s, T) == {"moved": 1, "kept": 0}


def test_a_second_run_moves_nothing_and_another_company_is_never_touched():
    s, token = mailed()
    post(s, token)
    s.suppressions.append(dict(s.suppressions[0], tenantId=OTHER, addressHash=address_hash(KEY, ADDRESS)))
    rotate(s)
    assert rehash_suppressions(s, T) == {"moved": 1, "kept": 0}
    assert rehash_suppressions(s, T) == {"moved": 0, "kept": 0}
    assert s.suppressions[1]["addressHashKeyId"] == "key_v1"
    assert set(rows_per_version(s, T)) == {"key_v1", "key_v2"}


def test_a_version_counts_as_used_while_a_send_record_or_an_unsubscribe_link_names_it():
    s, _ = mailed()
    rotate(s)
    assert rows_per_version(s, T) == {
        "key_v1": {"suppressions": 0, "recipient_claims": 1, "provider_messages": 1, "unsubscribe_tokens": 1},
        "key_v2": {"suppressions": 0, "recipient_claims": 0, "provider_messages": 0, "unsubscribe_tokens": 0}}


def test_without_a_current_key_nothing_moves():
    s, token = mailed()
    post(s, token)
    s.hash_key_current.clear()
    with pytest.raises(SendRefused):
        rehash_suppressions(s, T)
    assert s.suppressions[0]["addressHashKeyId"] == "key_v1"
