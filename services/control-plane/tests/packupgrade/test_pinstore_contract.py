"""CMP-047: what every `PinStore` must do inside its own write, whatever the registry checked before it. CMP-054 adds
its real store to `STORES`; the test uses the port only. All data is fictional."""
import pytest

from packupgrade.fakes import FakePinStore, FakeUpgradeStore
from packupgrade.ports import StoreConflict



def fakes():
    """A pin store and the schedule store that shares its transactions."""
    store, schedules = FakePinStore(), FakeUpgradeStore()
    store.schedules = schedules
    return store, schedules


STORES = [fakes]


@pytest.fixture(params=STORES)
def both(request):
    return request.param()


@pytest.fixture
def store(both):
    return both[0]


def test_the_store_itself_refuses_a_second_use_of_one_approval(store):
    """Both writes name the row's real `rowSeq` and a new request id, so only the used approval can stop the second."""
    def commit(n, use):
        seq = store.get_row("tenant-c1", "SA")["rowSeq"]
        store.commit_pin("tenant-c1", "SA", seq, {"rowSeq": seq + 1, "pinSeq": n}, {"pinSeq": n}, f"req:{n}",
                         f"fingerprint-{n}", {"status": "moved"}, use, ("move", {"pinSeq": n}))

    def state():
        return (store.get_row("tenant-c1", "SA"), store.get_pin("tenant-c1", "SA"), store.get_request("req:2"),
                store.schedule_move("move"))

    store.put_row("tenant-c1", "SA", 0, {"rowSeq": 1})
    commit(1, "use-1")
    before = state()
    assert store.approval_used("use-1") and before[1:] == ({"pinSeq": 1}, None, {"pinSeq": 1})
    with pytest.raises(StoreConflict):
        commit(2, "use-1")
    assert state() == before  # refused means nothing was written
    commit(2, "use-2")  # the same write with an approval of its own lands
    assert store.get_pin("tenant-c1", "SA") == {"pinSeq": 2}


def test_a_request_id_is_taken_once_by_a_pin_write_or_a_cancel(store):
    """So of a forward move and its cancel exactly one is stored, whichever comes first."""
    def commit(rid):
        seq = store.get_row("tenant-c1", "SA")["rowSeq"]
        store.commit_pin("tenant-c1", "SA", seq, {"rowSeq": seq + 1, "pinSeq": seq}, {"pinSeq": seq}, rid, "fingerprint",
                         {"status": "moved"})

    store.put_row("tenant-c1", "SA", 0, {"rowSeq": 1})
    store.put_request("req:cancelled", "fingerprint", {"status": "cancelled"})
    with pytest.raises(StoreConflict):
        commit("req:cancelled")
    assert store.get_pin("tenant-c1", "SA") is None and store.get_row("tenant-c1", "SA") == {"rowSeq": 1}
    commit("req:moved")
    for rid, status in (("req:moved", "moved"), ("req:cancelled", "cancelled")):
        with pytest.raises(StoreConflict):
            store.put_request(rid, "fingerprint", {"status": "cancelled", "auditId": "audit:second"})
        assert store.get_request(rid) == ("fingerprint", {"status": status})


def test_the_history_grows_with_the_pin_in_one_write_and_never_shrinks(store):
    """Which versions a company has had (Q-948): a refused write adds nothing, and a removed draft stays in it."""
    def commit(n, rid):
        seq = store.get_row("tenant-c1", "SA")["rowSeq"]
        store.commit_pin("tenant-c1", "SA", seq, {"rowSeq": seq + 1, "pinSeq": n}, {"pinSeq": n}, rid, "fingerprint",
                         {"status": "moved"})

    store.put_row("tenant-c1", "SA", 0, {"rowSeq": 1})
    assert store.pin_history("tenant-c1", "SA") == []
    commit(1, "req:1")
    with pytest.raises(StoreConflict):
        commit(2, "req:1")
    assert store.pin_history("tenant-c1", "SA") == [{"pinSeq": 1}]
    store.put_row("tenant-c1", "SA", 2, {"rowSeq": 3})
    commit(2, "req:2")
    assert store.pin_history("tenant-c1", "SA") == [{"pinSeq": 1}, {"pinSeq": 2}]
    assert store.pin_history("tenant-c1", "SA")[-1] == store.get_pin("tenant-c1", "SA")
    assert store.pin_history("tenant-c2", "SA") == store.pin_history("tenant-c1", "AE") == []


@pytest.mark.parametrize("schedule, lands", [
    ({"state": "scheduled"}, False), ({"state": "held", "heldFrom": "scheduled", "holdReason": "move_failed"}, False),
    ({"state": "held", "heldFrom": "rolling_back", "holdReason": "staff"}, False),
    ({"state": "scheduled", "targetVersion": "0.4.0"}, True), ({"state": "scheduled", "countryCode": "AE"}, True),
    ({"state": "rolling_back"}, True), ({"state": "completed"}, True), (None, True)])
def test_a_roll_back_without_a_schedule_looks_at_the_open_schedule_inside_its_write(both, schedule, lands):
    """The caller looked just before; this schedule was stored in between."""
    store, schedules = both
    store.put_row("tenant-c1", "SA", 0, {"rowSeq": 1})
    if schedule is not None:
        schedules.put_schedule("upgrade:1", 0, {"id": "upgrade:1", "countryCode": "SA", "targetVersion": "0.3.0",
                                                "seq": 1, **schedule}, "req:create", "fingerprint", {})

    def commit():
        store.commit_pin("tenant-c1", "SA", 1, {"rowSeq": 2, "pinSeq": 1}, {"pinSeq": 1}, "req:1", "fingerprint",
                         {"status": "moved"}, "use-1", leaves="0.3.0")

    if lands:
        commit()
        assert store.get_pin("tenant-c1", "SA") == {"pinSeq": 1}
        return
    with pytest.raises(StoreConflict):
        commit()
    assert (store.get_row("tenant-c1", "SA"), store.get_pin("tenant-c1", "SA"), store.get_request("req:1")) == (
        {"rowSeq": 1}, None, None)
    assert not store.approval_used("use-1") and store.pin_history("tenant-c1", "SA") == []
