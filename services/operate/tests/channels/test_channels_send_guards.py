"""OPR-015 send guards: the push host allow-list, the address check per channel and the bounded send time. Every refusal
comes before the claim, the spend and the adapter. Look-alike and invisible characters are written as \\u escapes."""
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from channel_helpers import PASSED, Rig, by_channel, note, wait_until

import channels.service as service_mod
from channels import ChannelFailure, SendResult, load_catalog, render
from channels.service import check_address

HOSTS = ["push.example.test"]
APEXES = ("notify.windows.com", "push.apple.com")  # the two vendors whose subdomains may be listed, as ".<apex>"
PHONE = "+966500000001"


def refused(channel, reason, detail, address=None, setup=lambda r: None):
    """Notify once and check the refusal: no claim, no reservation, no attempt row, no send, no address shown."""
    r, touched = Rig(whatsapp=True), []
    r.opt_in(channel, address=address)
    r.guards.hosts = {*HOSTS, *("." + apex for apex in APEXES)}  # every hostile address also meets the subdomain rule
    r.claims.claim = lambda *a: touched.append("claim") or True
    r.budget.reserve = lambda *a: touched.append("reserve") or True
    setup(r)
    d = by_channel(r.svc.notify(note()))[channel]
    assert (d.status, d.reason) == ("refused", reason)
    assert touched == [] and r.push.sent == [] and r.wa.sent == []
    (row,) = [e for e in r.audit_log if e.get("channel") == channel]
    assert (row["outcome"], row.get("detail")) == (reason, detail)
    stored = r.bindings.get("t1", "u1", channel).address
    assert stored not in repr((d, r.audit_log, r.alerts)) and "evil" not in repr((d, r.audit_log))


@pytest.mark.parametrize("host", [
    "evil.example", "push.example.test.evil.example", "evilpush.example.test", "sub.push.example.test", "example.test",
    "push-example.test", "push.example.test..", ".push.example.test",
    "127.0.0.1", "2130706433", "0x7f000001", "0x7f.0.0.1", "0177.0.0.1", "127.1", "169.254.169.254", "127.0.0.1.",
    "localhost", "xn--ush-zed.example.test",  # the last is the punycode form of a Cyrillic look-alike
    "notify.windows.com.evil.test", "windows.com", "a.windows.com", "a.apple.com",
    *(form.format(apex) for apex in APEXES for form in (
        "{}", ".{}", "evil{}", "a.{}.evil.example", "a..{}", "-a.{}", "a-.{}", "xn--a.{}", "b.xn--a.{}", "a.{}.."))])
def test_push_host_not_on_the_list_is_refused(host):
    refused("push", "no_binding", "push_host", f"https://{host}/send/x")


@pytest.mark.parametrize("address", [
    "http://push.example.test/x", "ftp://push.example.test/x", "//push.example.test/x", "https:push.example.test/x",
    "https:///push.example.test/x", "http\u017f://push.example.test/x", "javascript:alert(1)", "device-token-1", PHONE,
    "https://push.example.test@evil.example/x", "https://user:pw@push.example.test/x", "https://@push.example.test/x",
    "https://push.example.test:8443/x", "https://push.example.test:80/x", "https://push.example.test:/x",
    "https://push.example.test:443@evil.example/x", "https://evil.example\\@push.example.test/x",
    "https://push.example.test\\.evil.example/x", "https://push.example.test#@evil.example/x",
    "https://push.example.test?@evil.example/x", "https://push.example.test", "https://push.example.test/x#y",
    "https://[::1]/x", "https://[::ffff:127.0.0.1]/x", "https://%70ush.example.test/x",
    "https://\u0440ush.example.test/x", "https://\uff50ush.example.test/x", "https://push\u3002example.test/x",
    "https://pu\u00adsh.example.test/x", "https://push.example.test/\u0440"])
def test_push_endpoint_that_is_not_plain_https_is_refused(address):
    refused("push", "no_binding", "address_format", address)


def test_push_host_is_matched_after_normalising_and_the_adapter_gets_the_checked_form():
    r = Rig()
    r.opt_in("push", address="HTTPS://PUSH.Example.TEST.:443/send/AbC?k=v")
    assert by_channel(r.svc.notify(note()))["push"].status == "sent"
    assert r.push.sent[0].address == "https://push.example.test/send/AbC?k=v"


@pytest.mark.parametrize("apex", APEXES)
def test_a_listed_vendor_suffix_allows_its_subdomains_only(apex):
    for host in (f"a.{apex}", f"a.b.{apex}", f"WNS2-by3p.{apex.upper()}."):
        r = Rig()
        r.opt_in("push", address=f"https://{host}/w/?token=x")
        r.guards.hosts = {"push.example.test", "." + apex}
        assert by_channel(r.svc.notify(note()))["push"].status == "sent"
        assert r.push.sent[0].address == f"https://{host.lower().removesuffix('.')}/w/?token=x"
    (other,) = set(APEXES) - {apex}
    for stored in (["push.example.test"], ["." + other], [f"b.{apex}"], [apex], [".com"]):  # only what is stored counts
        with pytest.raises(ChannelFailure) as e:
            check_address("push", f"https://a.{apex}/w/x", stored)
        assert e.value.detail == "push_host"


@pytest.mark.parametrize("address", [
    "966500000001", "00966500000001", "+0966500000001", "+123456", "+1234567890123456", "+966-500000001", "++966500000001",
    "+966 500000001", "tel:+966500000001", "+966500000001;ext=1", "+966500000001,+966500000002", "+9665000000O1",
    "+\u0669\u0666\u0666\u0665\u0660\u0660\u0660\u0660\u0660\u0660\u0660\u0661", "\uff0b966500000001", "+966500000001\u200e",
    "a@example.test", "https://push.example.test/x"])
def test_phone_that_is_not_e164_is_refused(address):
    refused("whatsapp", "no_binding", "address_format", address)


@pytest.mark.parametrize("address", [
    "", "a", "a@", "@example.test", "a@example", "a@b@example.test", "a@example.test\n", "a@example.test,b@example.test",
    "<a@example.test>", "a\r\nBcc:b@example.test", ".a@example.test", "a..b@example.test", "a.@example.test", "a@[1.2.3.4]",
    "a@1.2.3.4", "a@-x.test", "a@ex\u0430mple.test", "\u0430@example.test", "a@xn--exmple-4nf.test",
    "a%evil.example@example.test", "a" * 65 + "@example.test", "a@" + "b." * 125 + "test", PHONE, None])
def test_email_that_is_not_one_plain_address_is_refused(address):
    with pytest.raises(ChannelFailure) as e:
        check_address("email", address, HOSTS)
    assert (e.value.code, e.value.detail) == ("no_binding", "address_format") and str(e.value) == "no_binding"


def test_each_channel_takes_its_own_address_and_an_unknown_channel_none():
    for channel, address in (("email", "a.o'b+c@mail.example.test"), ("whatsapp", PHONE), ("whatsapp", "+2901234")):
        assert check_address(channel, address, None) == address
    for channel in ("sms", "", None):
        with pytest.raises(ChannelFailure):
            check_address(channel, PHONE, HOSTS)


def broken(*a):
    raise OSError("https://push.example.test/send/push-addr-u1")


@pytest.mark.parametrize("hosts", [
    None, [], set(), "push.example.test", b"push.example.test", {"push.example.test": 1}, 7, ["push.example.test", None],
    ["push.example.test", ""], ["push.example.test", "*.example.test"], ["push.example.test", "Other.example.test"],
    ["push.example.test", "https://push.example.test"], ["push.example.test", "push.example.test:443"],
    ["push.example.test", "10.0.0.1"], ["push.example.test", "a.0x7f"], ["push.example.test", "localhost"],
    ["push.example.test", "xn--ush-zed.example.test"], ["push.example.test", "x.example.test\n"], [".com"],
    [".windows.com"], [".googleapis.com"], [".example.test"], ["*.push.apple.com"], ["..push.apple.com"],
    [".a.push.apple.com"], [".Push.apple.com"], [".push.apple.com."], [".push.apple.com", ".com"], broken])
def test_a_missing_empty_or_unreadable_allow_list_refuses_every_push(hosts):
    refused("push", "store_unavailable", "push_hosts_unreadable",
            setup=lambda r: setattr(r.guards, *(("push_hosts", hosts) if hosts is broken else ("hosts", hosts))))


@pytest.mark.parametrize("seconds", [None, 0, -1, 1e-12, 0.99, "5", True, float("nan"), float("inf"), 10.5, 10 ** 400, broken])
@pytest.mark.parametrize("channel", ["push", "whatsapp"])
def test_a_missing_or_unreadable_send_limit_refuses(channel, seconds):
    refused(channel, "store_unavailable", "send_limit_unreadable",
            setup=lambda r: setattr(r.guards, *(("send_seconds", seconds) if seconds is broken else ("seconds", seconds))))


def test_no_guard_store_refuses_every_channel():
    refused("push", "store_unavailable", "push_hosts_unreadable", setup=lambda r: setattr(r.svc, "_guards", None))
    refused("whatsapp", "store_unavailable", "send_limit_unreadable", setup=lambda r: setattr(r.svc, "_guards", None))


def test_the_stored_list_is_read_for_every_send():
    r = Rig()
    r.opt_in("push")
    assert by_channel(r.svc.notify(note()))["push"].status == "sent"
    r.guards.hosts = {"other.example.test"}
    assert by_channel(r.svc.notify(note(event_id="evt-0002")))["push"].reason == "no_binding" and len(r.push.sent) == 1


@pytest.mark.parametrize("answer", [True, None, 0, "no"])
@pytest.mark.parametrize("channel", ["push", "whatsapp"])
def test_an_adapter_that_does_not_declare_it_never_follows_redirects_is_refused(channel, answer):
    refused(channel, "adapter_failed", "redirects_not_refused",
            setup=lambda r: setattr(r.svc._adapters[channel], "follows_redirects", answer))


def hanging(channel="whatsapp", answer=lambda: SendResult("late-1", 3), seconds=PASSED):
    """A rig whose adapter waits for `r.gate`, then gives `answer`; `r.calls` counts the sends."""
    r = Rig(whatsapp=True, budget=100)
    r.opt_in(channel)
    r.gate, r.calls, r.guards.seconds = threading.Event(), [], seconds

    def send(message):
        r.calls.append(message)
        r.gate.wait(120)
        return answer()

    r.svc._adapters[channel].send = send
    return r


def join_sends():
    for t in threading.enumerate():
        if t.name == "channel-send":
            t.join(120)


def test_a_send_past_its_limit_is_unknown_keeps_claim_and_spend_and_is_never_sent_again(monkeypatch):
    monkeypatch.setattr(service_mod, "Event", threading.Event)  # the real clock, with the shortest limit of one second
    r = hanging()
    d = by_channel(r.svc.notify(note()))["whatsapp"]  # comes back although the adapter still waits for the gate
    assert (d.status, d.reason, d.message_id) == ("unknown", "outcome_unknown", None)
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "duplicate"  # while the first is still out
    r.gate.set()
    join_sends()
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "duplicate" and len(r.calls) == 1
    # The late acceptance adds a true row and its real cost; the unknown row and the returned result stay as they were.
    rows = [e for e in r.audit_log if e["channel"] == "whatsapp" and e["outcome"] != "duplicate"]
    assert [e["outcome"] for e in rows] == ["attempt", "outcome_unknown", "sent_late"]
    assert len({e["attempt_id"] for e in rows}) == 1 and PHONE not in repr(rows)
    assert (rows[2]["message_id"], rows[2]["cost_units"], r.budget.used) == ("late-1", 3, {"t1": 3})
    assert (d.status, d.message_id) == ("unknown", None)


def test_a_late_failure_does_not_turn_unknown_into_not_sent():
    r = hanging(answer=broken)
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "unknown"
    r.gate.set()
    join_sends()
    assert r.outcomes("whatsapp") == ["attempt", "outcome_unknown"] and r.budget.used == {"t1": 1}


def test_an_adapter_that_reports_its_own_timeout_is_unknown_too():
    r = Rig()
    r.opt_in("push")
    r.push.fail_with = TimeoutError("read timed out")
    assert by_channel(r.svc.notify(note()))["push"].status == "unknown"
    assert r.outcomes("push") == ["attempt", "outcome_unknown"]
    assert by_channel(r.svc.notify(note()))["push"].reason == "duplicate"


def test_the_unknown_row_is_written_before_the_late_row():
    r = hanging()
    write = r.svc._audit

    def slow(event):
        if event["outcome"] == "outcome_unknown":
            r.gate.set()
            time.sleep(0.2)
        write(event)

    r.svc._audit = slow
    r.svc.notify(note())
    join_sends()
    assert r.outcomes("whatsapp") == ["attempt", "outcome_unknown", "sent_late"]


def test_parallel_sends_around_the_limit_each_get_exactly_one_true_outcome(monkeypatch):
    class Race(threading.Event):  # the limit runs out at about the moment of the answer, on either side of it
        def wait(self, timeout=None):
            return super().wait(rng.uniform(0, 0.002))

    r, sends, rng = Rig(), [], random.Random(15)
    r.opt_in("push")
    monkeypatch.setattr(service_mod, "Event", Race)
    monkeypatch.setattr(service_mod, "MAX_SENDS_IN_FLIGHT", 1000)
    monkeypatch.setattr(service_mod, "MAX_TENANT_SENDS_IN_FLIGHT", 1000)

    def send(message):
        sends.append(message.idempotency_key)
        time.sleep(rng.uniform(0, 0.002))
        return SendResult("m-" + message.idempotency_key)

    r.push.send = send
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(lambda i: by_channel(r.svc.notify(note(event_id=f"evt-{i}")))["push"], range(160)))
    join_sends()
    rows = {}
    for e in r.audit_log:
        if e["channel"] == "push":
            rows.setdefault(e["event_id"], []).append(e["outcome"])
    assert len(sends) == len(set(sends)) == 160 and {d.status for d in got} <= {"sent", "unknown"}
    for i, d in enumerate(got):
        want = ["attempt", "sent"] if d.status == "sent" else ["attempt", "outcome_unknown", "sent_late"]
        assert rows[f"evt-{i}"] == want


def test_an_interrupt_while_waiting_still_records_the_unknown_outcome(monkeypatch):
    class Interrupted(threading.Event):
        def wait(self, timeout=None):
            wait_until(lambda: r.calls)  # the send has begun; before that an exit cancels it
            raise KeyboardInterrupt

    r = hanging("push")
    monkeypatch.setattr(service_mod, "Event", Interrupted)
    with pytest.raises(KeyboardInterrupt):
        r.svc.notify(note())
    assert r.outcomes("push") == ["attempt", "outcome_unknown"]
    r.gate.set()
    join_sends()


def test_an_exception_of_a_store_never_puts_its_own_detail_in_the_audit():
    class Failing(Exception):
        detail = PHONE

    class Lazy:
        tenant_id, user_id, channel, active, verified_at = "t1", "u1", "whatsapp", True, 1000.0

        @property
        def address(self):
            raise Failing(PHONE)

    r = Rig(whatsapp=True)
    r.opt_in("whatsapp")
    r.svc._bindings = type("Store", (), {"get": lambda self, *a: Lazy()})()
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "store_unavailable"
    assert PHONE not in repr(r.audit_log) and all("detail" not in row for row in r.audit_log)


def test_unknown_never_renders_as_not_sent():
    assert render("outcome_unknown") == {"code": "outcome_unknown", "message_key": "channels.errors.outcome_unknown"}
    texts = {locale: load_catalog()[locale]["errors"] for locale in ("en", "ar")}
    assert "could not confirm" in texts["en"]["outcome_unknown"] and texts["ar"]["outcome_unknown"]
    assert "already sent" not in texts["en"]["duplicate"]  # a first send may be unknown or may have failed


def test_the_copy_of_the_stored_list_that_was_checked_is_the_one_used(monkeypatch):
    real = service_mod._PUSH_HOST

    class Swaps:
        def fullmatch(self, host):  # the stored list changes under our feet while it is being checked
            r.guards.hosts[:] = ["evil.example.test"]
            return real.fullmatch(host)

    r = Rig()
    r.opt_in("push", address="https://evil.example.test/x")
    r.guards.hosts = list(HOSTS)
    monkeypatch.setattr(service_mod, "_PUSH_HOST", Swaps())
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_binding" and r.push.sent == []


def test_a_host_longer_than_253_characters_is_refused_even_under_a_listed_suffix():
    suffix = ".push.apple.com"
    for length, ok in ((253, True), (254, False)):
        head = ("a" * 63 + ".") * 3
        host = head + "b" * (length - len(head) - len(suffix)) + suffix
        assert len(host) == length
        if ok:
            assert check_address("push", f"https://{host}/x", {suffix}) == f"https://{host}/x"
        else:
            with pytest.raises(ChannelFailure) as e:
                check_address("push", f"https://{host}/x", {suffix})
            assert e.value.detail == "push_host"
