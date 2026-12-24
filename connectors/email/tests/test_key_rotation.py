"""DSC-026: the address-hash key changes with an overlap (contract section 7, secrets-management S27)."""

import copy
import itertools
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import SendRefused, address_hash, suppressed  # noqa: E402
from email_connector.key_rotation import rehash_suppressions, rows_per_version  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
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


def change_during(store, at):
    """Run the four steps of a key change while others read the store: step i just before read number ``at[i]``."""
    steps = [lambda: store.hash_keys.update({T: dict(store.hash_keys[T], key_v2=NEW)}),
             lambda: store.hash_key_current.update({T: "key_v2"}), lambda: rehash_suppressions(store, T), lambda: drop_old(store)]
    plain, reads, todo = (store.get, store.rows), itertools.count(), list(zip(at, steps))

    def counted(read):
        def call(*args):
            n = next(reads)
            while todo and todo[0][0] <= n:
                watched, (store.get, store.rows) = (store.get, store.rows), plain  # the job's own reads do not count
                todo.pop(0)[1]()
                store.get, store.rows = watched
            return read(*args)
        return call
    store.get, store.rows = map(counted, plain)
    return todo


@pytest.mark.parametrize("at", list(itertools.combinations_with_replacement(range(6), 4)))
def test_the_lookup_finds_an_opt_out_wherever_the_key_changes_and_nobody_else_is_held_back(at):
    for address, found in ((ADDRESS, True), ("ct_b@inbox.example.test", False)):
        s, token = mailed()
        post(s, token)
        change_during(s, at)
        assert suppressed(s, T, address, "marketing") is found


def test_a_send_never_reaches_an_opted_out_person_wherever_the_key_changes():
    for n in itertools.count():
        s, token = mailed()
        post(s, token)
        send, provider = again(s, 1), SandboxProvider()
        todo = change_during(s, (n,) * 4)
        refused("EML-005", s, send, provider=provider)
        assert provider.outbox == []
        if todo:  # the send ended before read n: every read was tried
            break
    assert n > 10


def test_an_opt_out_under_a_key_that_is_gone_stops_every_send_of_that_company_only():
    s = lost_key()
    refused("unavailable", s, again(s, 1))
    s.suppressions[0]["tenantId"] = OTHER
    assert run(s, again(s, 2))[0]["sent"] == ["ct_a"]


def key_alerts(store):
    return [a for a in store.audit if a["code"] == "optout_key_missing"]


def lost_key():
    """ct_a opted out under key_v1; the contact has another address by now, and key_v1 is gone."""
    s, token = mailed()
    post(s, token)
    s.consents = [c for c in s.consents if c["status"] == "granted"]
    s.contacts[(T, "ct_a")] = dict(s.contacts[(T, "ct_a")], address="other@inbox.example.test")
    drop_old(s)
    s.hash_key_current[T] = "key_v2"
    s.audit.clear()
    return s


def test_a_lost_key_is_alerted_once_for_each_company_and_key_and_not_for_each_mail():
    s = lost_key()
    for n in range(3):
        refused("unavailable", s, again(s, n))
    refused("unavailable", s, confirm(s, dict(base("transactional"), idempotencyKey="01JF0000000000000000000020")))
    first = {"event": "email.send_refused", "tenantId": T, "code": "optout_key_missing", "addressHashKeyId": "key_v1", "alert": True}
    assert s.audit == [first]
    s.suppressions += [dict(s.suppressions[0], addressHashKeyId="key_v0"), dict(s.suppressions[0], tenantId=OTHER)]
    s.hash_keys[OTHER] = {"key_v2": NEW}
    for tenant in (T, OTHER, T, OTHER):
        with pytest.raises(SendRefused):
            suppressed(s, tenant, ADDRESS, "marketing")
    assert s.audit == [first, dict(first, addressHashKeyId="key_v0"), dict(first, tenantId=OTHER)]


def test_a_key_change_that_works_raises_no_alert():
    s, token = mailed()
    post(s, token)
    change_during(s, (1, 1, 1, 1))
    assert suppressed(s, T, "ct_b@inbox.example.test", "marketing") is False and key_alerts(s) == []


@pytest.mark.parametrize("table", ["audit", "optout_key_alerts"])
def test_an_alert_that_could_not_be_written_still_refuses_and_is_written_by_the_next_send(table):
    s = lost_key()
    s.fail_tables = {table}
    refused("unavailable", s, again(s, 1))
    assert key_alerts(s) == []
    s.fail_tables = set()
    refused("unavailable", s, again(s, 2))
    refused("unavailable", s, again(s, 3))
    assert len(key_alerts(s)) == 1


def test_the_repair_in_the_readme_lets_mail_go_out_again_and_keeps_the_opt_out():
    s = lost_key()
    refused("unavailable", s, again(s, 1))
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": NEW}  # step 2: the key job holds the version again, for lookup
    assert run(s, again(s, 2))[0]["sent"] == ["ct_a"]
    s.contacts[(T, "ct_a")] = dict(s.contacts[(T, "ct_a")], address=ADDRESS)  # the address that opted out
    refused("EML-005", s, again(s, 3))
    assert rehash_suppressions(s, T) == {"moved": 1, "kept": 0}  # step 3
    assert rows_per_version(s, T)["key_v1"]["suppressions"] == 0
    assert len(key_alerts(s)) == 1


def test_a_key_that_is_lost_again_after_the_repair_is_alerted_again():
    s = lost_key()
    refused("unavailable", s, again(s, 1))
    s.hash_keys[T] = {"key_v1": KEY, "key_v2": NEW}
    assert rehash_suppressions(s, T) == {"moved": 0, "kept": 1}  # another address by now: the entry keeps its version
    drop_old(s)
    refused("unavailable", s, again(s, 2))
    assert len(key_alerts(s)) == 2


def test_the_address_that_was_checked_is_the_one_that_is_mailed():
    s, token = mailed()
    post(s, token)  # ADDRESS opted out
    was = s.contacts[(T, "ct_a")]
    new, provider, read = dict(was, address="new@inbox.example.test"), SandboxProvider(), s.get
    stamp = (NOW + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    s.consents.append(dict(s.consents[0], id="cr_again", recordedAt=stamp, capturedAt=stamp))
    seen = []

    def get(table, key):
        if table == "contacts":
            seen.append(key)
            return new if len(seen) == 1 else was  # the contact goes back to the old address after the check
        return read(table, key)
    send = confirm(s, dict(base(), idempotencyKey="01JF0000000000000000000011", consentRef="cr_again"))
    s.get = get
    run(s, send, provider=provider)
    assert [m["to"] for m in provider.outbox] == ["new@inbox.example.test"]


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
