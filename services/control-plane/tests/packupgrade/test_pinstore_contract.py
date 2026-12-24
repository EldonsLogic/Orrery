"""CMP-047: what every `PinStore` must do inside its own write, whatever the registry checked before it. CMP-054 adds
its real store to `STORES`; the test uses the port only. All data is fictional."""
import pytest

from packupgrade.fakes import FakePinStore
from packupgrade.ports import StoreConflict

STORES = [FakePinStore]


@pytest.fixture(params=STORES)
def store(request):
    return request.param()


def test_the_store_itself_refuses_a_second_use_of_one_approval(store):
    """Both writes name the row's real `rowSeq` and a new request id, so only the used approval can stop the second."""
    def commit(n, use):
        seq = store.get_row("tenant-c1", "SA")["rowSeq"]
        store.commit_pin("tenant-c1", "SA", seq, {"rowSeq": seq + 1, "pinSeq": n}, {"pinSeq": n}, f"req:{n}",
                         f"fingerprint-{n}", {"status": "moved"}, use)

    def state():
        return store.get_row("tenant-c1", "SA"), store.get_pin("tenant-c1", "SA"), store.get_request("req:2")

    store.put_row("tenant-c1", "SA", 0, {"rowSeq": 1})
    commit(1, "use-1")
    before = state()
    assert store.approval_used("use-1") and before[1:] == ({"pinSeq": 1}, None)
    with pytest.raises(StoreConflict):
        commit(2, "use-1")
    assert state() == before  # refused means nothing was written
    commit(2, "use-2")  # the same write with an approval of its own lands
    assert store.get_pin("tenant-c1", "SA") == {"pinSeq": 2}
