"""PLT-047: the identity lookup the two staff approval gates call at decision time
(`same_human_as_any`). Synthetic data only."""
import pytest
from conftest import email

from identity import Channel, IdentityError, Person, StaffIdentity


def code(fn):
    with pytest.raises(IdentityError) as e:
        fn()
    return e.value.code


def row(w, sid, **kw):
    # unchecked test write: links and channels as a real store could hold them
    w.repo._store_staff(StaffIdentity(sid, sid, mfa_enrolled=True, **kw))


def test_unrelated_accounts_are_not_the_same_human(w):
    row(w, "s-a")
    row(w, "s-b")
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is False
    assert w.idn.same_human_as_any("s-a", ()) is False


def test_link_in_either_direction_or_through_a_chain(w):
    row(w, "s-a", linked_staff_ids=frozenset({"s-b"}))  # one-way: a lists b
    row(w, "s-b")
    row(w, "s-c", linked_staff_ids=frozenset({"s-d"}))
    row(w, "s-d", linked_staff_ids=frozenset({"s-e"}))
    row(w, "s-e")
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is True
    assert w.idn.same_human_as_any("s-b", ("s-a",)) is True  # reverse of a one-way link
    assert w.idn.same_human_as_any("s-c", ("s-x", "s-e")) is True  # chain, any party
    assert w.idn.same_human_as_any("s-e", ("s-c",)) is True


def test_shared_verified_channel_marks_one_human(w):
    row(w, "s-a", verified_channels=frozenset({Channel("email", "Same@Example.test")}))
    row(w, "s-b", verified_channels=frozenset({Channel("email", "same@example.test")}))
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is True


def test_customer_person_party(w):
    w.repo.put_person(Person("p-1", "p-1", frozenset({email("p1@example.test")})))
    w.repo.put_person(Person("p-2", "p-2", frozenset({email("p2@example.test")})))
    row(w, "s-a", linked_person_ids=frozenset({"p-1"}))
    row(w, "s-b", verified_channels=frozenset({email("p2@example.test")}))
    row(w, "s-c", linked_staff_ids=frozenset({"s-a"}))  # c is a's other account
    assert w.idn.same_human_as_any("s-a", ("p-1",)) is True        # linked person
    assert w.idn.same_human_as_any("s-c", ("p-1",)) is True        # through the link group
    assert w.idn.same_human_as_any("s-b", ("p-2",)) is True        # shared channel
    assert w.idn.same_human_as_any("s-b", ("p-1",)) is False


def test_party_staff_row_linked_to_reviewer_person(w):
    # the party's own group lists a person the reviewer's group lists too
    w.repo.put_person(Person("p-9", "p-9"))  # a linked person must exist (review item 1)
    row(w, "s-a", linked_person_ids=frozenset({"p-9"}))
    row(w, "s-b", linked_person_ids=frozenset({"p-9"}))
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is True


def test_id_with_no_identity_record_is_not_a_match(w):
    # agent ids and external refs have no record to compare; callers compare ids
    row(w, "s-a")
    assert w.idn.same_human_as_any("s-a", ("agent-1", "req-1")) is False
    assert w.idn.same_human_as_any("s-a", ("s-a",)) is True


def test_lookup_failures_fail_closed(w):
    row(w, "s-a", linked_staff_ids=frozenset({"s-gone"}))  # dangling link
    row(w, "s-b")
    assert code(lambda: w.idn.same_human_as_any("s-a", ("s-b",))) == "IDN-071"
    assert code(lambda: w.idn.same_human_as_any("s-b", ("s-a",))) == "IDN-071"  # party side
    assert code(lambda: w.idn.same_human_as_any("s-missing", ("s-b",))) == "IDN-071"
    assert code(lambda: w.idn.same_human_as_any("s-b", "s-a")) == "IDN-071"     # not a list
    assert code(lambda: w.idn.same_human_as_any("s-b", (None,))) == "IDN-071"
    assert code(lambda: w.idn.same_human_as_any(None, ("s-b",))) == "IDN-071"


def test_store_error_fails_closed(w):
    row(w, "s-a")
    row(w, "s-b")

    def boom(*a, **k):
        raise RuntimeError("store down")
    w.repo.staff_linking_to = boom
    with pytest.raises(IdentityError) as e:
        w.idn.same_human_as_any("s-a", ("s-b",))
    assert (e.value.code, e.value.reason) == ("IDN-071", "link_lookup_failed")


# -- review of #629 (Eldon line-by-line, item 1) --------------------------------
def test_linked_person_channel_joins_the_group_approver_side(w):
    # the approver's linked customer person holds the channel a staff party holds
    w.repo.put_person(Person("p-1", "p-1", frozenset({email("Shared@example.test")})))
    row(w, "s-a", linked_person_ids=frozenset({"p-1"}))
    row(w, "s-b", verified_channels=frozenset({email("shared@example.test")}))
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is True


def test_linked_person_channel_joins_the_group_party_side(w):
    w.repo.put_person(Person("p-1", "p-1", frozenset({email("shared@example.test")})))
    row(w, "s-a", verified_channels=frozenset({email("shared@example.test")}))
    row(w, "s-b", linked_person_ids=frozenset({"p-1"}))
    assert w.idn.same_human_as_any("s-a", ("s-b",)) is True


def test_linked_person_without_a_record_fails_closed(w):
    row(w, "s-a", linked_person_ids=frozenset({"p-gone"}))
    row(w, "s-b")
    assert code(lambda: w.idn.same_human_as_any("s-a", ("s-b",))) == "IDN-071"
    assert code(lambda: w.idn.same_human_as_any("s-b", ("s-a",))) == "IDN-071"


# -- partner review of #629, Medium 1 ----------------------------------------------
def test_id_held_by_a_staff_and_a_person_record_is_compared_as_both(w):
    # staff ids and person ids are separate stores, so one id can name a record in
    # each: a staff hit must not skip the person comparison
    row(w, "s-a", verified_channels=frozenset({email("a@example.test")}))
    row(w, "dup-1")  # unrelated staff row
    w.repo.put_person(Person("dup-1", "dup-1", frozenset({email("a@example.test")})))
    assert w.idn.same_human_as_any("s-a", ("dup-1",)) is True
