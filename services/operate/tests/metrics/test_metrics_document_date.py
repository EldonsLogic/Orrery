"""OPR-008, ADR-0172: a figure counts a document or a payment on its own date, the one the books use (`posting_date`),
never at the moment the event was written. An event without that date gives no figure."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services/blueprint/events"))

from evstream import Context, EventError, MemoryStore, build_event  # noqa: E402

from metric_people import reads_all  # noqa: E402
from metrics import MetricError, MetricService, default_registry  # noqa: E402
from metrics.registry import parse_window  # noqa: E402
from metrics.words import NOT_OFF  # noqa: E402

T = "t_abc"
OWNER = reads_all(T, "u1", "owner")
CONTRACT = json.loads((ROOT / "services/blueprint/events/schemas/data.record.schema.json").read_text(encoding="utf-8"))[
    "$defs"]["document_issued"]["properties"]
DATA = {"einvoice_status": "cleared", "document_id": "INV-1", "document_type": "invoice", "currency": "SAR",
        "total": "10.00", "tax_total": "1.00"}
MONTHLY = ("sales.revenue", "sales.revenue_net", "sales.order_count")


def event(day, typ="document.issued", seq=1, at="2026-07-01T10:00:00.000Z", **data):
    """`at`, the moment of writing, is in another month than every date used here."""
    data = {**DATA, "amount": "4.00", "posting_date": day, **data}
    return {"event_id": f"E{seq}", "type": typ, "tenant_id": T, "sequence": seq, "occurred_at": at, "data": data}


def ask(events, metric, **params):
    if metric != "sales.order_count":
        params["currency"] = "SAR"
    return MetricService(default_registry(), lambda t: events).get(OWNER, metric, params)["value"]


def code(fn, *a, **kw):
    with pytest.raises(MetricError) as e:
        fn(*a, **kw)
    return e.value.code


def test_a_document_entered_after_the_month_counts_in_the_month_of_its_date():
    """Dated 30 November, entered 2 December: November, as in the ledger."""
    late = [event("2026-11-30", at="2026-12-02T09:00:00.000Z")]
    assert [ask(late, m, period="2026-11") for m in MONTHLY] == ["10.00", "9.00", 1]
    assert [ask(late, m, period="2026-12") for m in MONTHLY] == ["0.00", "0.00", 0]


@pytest.mark.parametrize("at", ["2026-11-30T22:30:00.000Z", "2026-12-01T00:00:00.000Z", "2026-12-01T20:59:59.999Z", "nonsense", None])
def test_the_moment_of_writing_plays_no_part(at):
    """An invoice of 1 December, written at 01:30 in Riyadh, is 30 November in UTC and still counts in December."""
    first = [event("2026-12-01", at=at)]
    assert (ask(first, "sales.order_count", period="2026-11"), ask(first, "sales.order_count", period="2026-12")) == (0, 1)


def test_a_balance_counts_documents_and_payments_up_to_their_day():
    both = [event("2026-11-20"), event("2026-11-21", "payment.created", 2)]
    assert [ask(both, "finance.receivables_outstanding", as_of=f"2026-11-{d}") for d in (19, 20, 21)] == ["0.00", "10.00", "6.00"]


def test_a_correction_counts_on_its_own_date():
    """A credit note of December for an invoice of November changes December; November stays as it was."""
    both = [event("2026-11-30"), event("2026-12-03", seq=2, document_type="credit_note", total="4.00", tax_total="0.40")]
    assert [ask(both, "sales.revenue", period=p) for p in ("2026-11", "2026-12")] == ["10.00", "-4.00"]


@pytest.mark.parametrize("typ", ["sales_invoice.cancelled", "document.cancelled", "credit_note.cancelled", "payment.cancelled"])
def test_a_cancelled_document_is_not_taken_off_yet(typ):
    """OPR-047 changes this on purpose, and with it the sentence beside every figure (`NOT_OFF`)."""
    before = [event("2026-11-20")]
    after = [*before, event("2026-11-21", typ, 2, id="INV-1", changes={"status": "cancelled"})]
    for events in (before, after):
        assert [ask(events, m, period="2026-11") for m in MONTHLY] == ["10.00", "9.00", 1]
        assert ask(events, "finance.receivables_outstanding", as_of="2026-11-30") == "10.00"
    assert "cancelled document is not taken off yet" in NOT_OFF["en"] and "الملغى" in NOT_OFF["ar"]


def test_an_undated_document_stays_a_refusal_whatever_is_written_after_it():
    """Why the contract asks for the date: neither a new event nor the same one again takes the place of the first."""
    again = [event(None), {**event("2026-11-20", seq=2), "causation_id": "E1"}, {**event("2026-11-20", seq=3), "event_id": "E1"}]
    assert code(ask, again, "sales.revenue", period="2026-11") == "MET-006"


def test_the_first_and_the_last_day_belong_to_the_month():
    days = [event(d, seq=n) for n, d in enumerate(("2026-10-31", "2026-11-01", "2026-11-30", "2026-12-01"), 1)]
    assert [ask(days, "sales.order_count", period=p) for p in ("2026-10", "2026-11", "2026-12")] == [1, 2, 1]
    assert ask([event("2028-02-29")], "sales.order_count", period="2028-02") == 1


BAD = [None, "", "2026-11", "2026-11-31", "2026-02-29", "2026-13-01", "0000-11-02", "2026-11-2", "20261102", "2026-W45-1",
       " 2026-11-02", "2026-11-02\n", "2026-11-02T10:00:00Z", "02-11-2026", "٢٠٢٦-١١-٠٢", 20261102, ["2026-11-02"], {}, True,
       type("Text", (str,), {})("2026-11-02")]


@pytest.mark.parametrize("day", BAD)
def test_without_a_date_that_can_be_read_there_is_no_figure_at_all(day):
    """Also when only one document has none, and for a month it may not belong to: nobody can tell which one it is."""
    broken = [event("2026-10-05", seq=2), event(day)]
    for metric in MONTHLY:
        assert code(ask, broken, metric, period="2026-10") == "MET-006"
    assert code(ask, broken, "finance.receivables_outstanding", as_of="2026-10-31") == "MET-006"
    paid = [event("2026-10-05"), event(day, "payment.created", 2)]
    assert code(ask, paid, "finance.receivables_outstanding", as_of="2026-10-31") == "MET-006"
    assert ask(paid, "sales.revenue", period="2026-10") == "10.00"  # this figure reads no payments


@pytest.mark.parametrize("event_like", [{"data": None}, {"data": "x"}, {"data": {}}, {}])
def test_an_event_without_data_gives_no_figure(event_like):
    e = {**{k: v for k, v in event("2026-11-02").items() if k != "data"}, **event_like}
    assert code(ask, [e], "sales.order_count", period="2026-11") == "MET-006"


def test_the_event_contract_takes_the_date_and_our_stream_carries_it():
    store, ctx = MemoryStore(), Context(T, "user", "u1", "erp", correlation_id="c1")

    def write(data):
        return store.append(build_event(ctx, "document.issued", data, subject={"entity": "invoice", "id": "INV-1"},
                                        clock=lambda: datetime(2026, 12, 2, 9, tzinfo=timezone.utc)))
    write({**DATA, "posting_date": "2026-11-30"})
    events = store.read(T, 0, 10)
    assert events[0]["occurred_at"].startswith("2026-12-02") and ask(events, "sales.revenue", period="2026-11") == "10.00"
    for day in ("2026-11", "30.11.2026", "2026-11-30T00:00:00Z", "2026-11-30\n", "2026-13-01", 20261130, None):
        with pytest.raises(EventError):
            write({**DATA, "posting_date": day})
    with pytest.raises(EventError):  # and without the date nothing is written: no later event could repair it
        write(DATA)
    assert len(store.read(T, 0, 10)) == 1
    assert re.search(CONTRACT["posting_date"]["pattern"], "2026-11-30")


def test_the_limits_are_days_without_an_hour_or_a_time_zone():
    assert [d.isoformat() for d in parse_window("month", {"period": "2026-12"})] == ["2026-12-01", "2027-01-01"]
    assert parse_window("as_of", {"as_of": "2026-11-30"})[1].isoformat() == "2026-12-01"
    for grain, params in (("month", {"period": "9999-12"}), ("as_of", {"as_of": "9999-12-31"}), ("as_of", {"as_of": "2026-11-31"})):
        assert code(parse_window, grain, params) == "MET-003"
