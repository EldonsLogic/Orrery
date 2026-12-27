"""OPR-027, ADR-0097 item 9: the host header comes from anybody, before any sign-in. Only the one spelling of a company's
address reaches the lookup, and lookups that hang leave every other company and every open stream alone."""
import threading

import pytest

from agui import handle_updates_request

from conftest import HOST, make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, allow_all, cfg_for, collect, note, notes
from test_updates_alerts import soon
from test_updates_calls import SOON, hang, within  # noqa: F401  (hang is a fixture)

OTHER = "other.example.test"


def connect(deps, host, token=None, **kw):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return handle_updates_request(deps, method="POST", headers=headers, host=host, body=b'{"surfaces":["inbox"]}',
                                  max_polls=1, sleep=lambda s: None, **kw)


@pytest.fixture
def seen(make, hang):
    """A lookup that answers at once for one company and hangs for everybody else; the hosts it was asked about."""
    deps, _ = make()
    asked, known = [], deps.resolve_tenant

    def lookup(host):
        asked.append(host)
        return known(host) if host == OTHER else hang()

    deps.resolve_tenant = lookup
    deps.updates = cfg_for(FakeFeed([note(1, tenant_id="t_other", audience_roles=("owner",))]), call_seconds=SOON)
    deps.updates.surface_roles = lambda tenant: {"inbox": ("owner",)}
    return deps, asked


def spellings(n):
    """Different texts that all name HOST."""
    for i in range(n):
        name = "".join(c.upper() if i >> k & 1 else c for k, c in enumerate(HOST))
        yield name + "." * (i % 2) + (f":{i + 1}" if i % 3 else "")


def test_many_spellings_of_one_address_are_one_address_and_another_company_is_served(seen):
    deps, asked = seen
    hosts = list(spellings(128))
    assert len(set(hosts)) == 128
    statuses = within(5, lambda: {connect(deps, h).status for h in hosts})  # nobody is signed in
    assert statuses == {500} and set(asked) == {HOST} and deps.updates._connecting.stuck() == len(asked) == 4
    deps.updates.call_seconds = 5
    res = connect(deps, OTHER, "tok-b")
    assert res.status == 200 and len(notes(collect(res)[0])) == 1


def test_invented_names_that_hang_use_up_no_place_of_an_open_stream(seen):
    deps, _ = seen
    deps.updates.call_seconds = 5
    res = connect(deps, OTHER, "tok-b")
    deps.updates._connecting._most, deps.updates.call_seconds = 8, SOON
    for i in range(12):
        assert connect(deps, f"made-up-{i}.example.test").status == 500
    assert deps.updates._connecting.stuck() == 8 and deps.updates._calls.stuck() == 0
    deps.updates.call_seconds = 5
    assert connect(deps, OTHER, "tok-b").status == 500  # the limit for lookups: nobody new can connect
    assert len(notes(collect(res)[0])) == 1


def test_a_lookup_without_an_answer_is_logged_and_alerted_without_naming_a_company_to_the_hook(seen, caplog):
    deps, _ = seen
    alerts = []
    deps.updates = cfg_for(FakeFeed(), call_seconds=SOON, on_alert=lambda *a: alerts.append(a))
    for i in range(3):
        connect(deps, f"made-up-{i}.example.test")
    assert soon(lambda: alerts) and alerts == [("lookup_refused", "")]  # one, not one per invented name
    assert deps.updates.call_refused_count == 3 and "name=lookup_refused host=made-up-2.example.test" in caplog.text


@pytest.mark.parametrize("host", ["ACME.Example.TEST", "acme.example.test.", "acme.example.test:443", "Acme.example.test.:8443"])
def test_every_spelling_of_a_served_address_connects(make, host):
    deps, _ = make()
    asked, known = [], deps.resolve_tenant
    deps.resolve_tenant = lambda h: asked.append(h) or known(h)
    deps.updates = cfg_for(FakeFeed([note(1)]))
    assert len(notes(collect(connect(deps, host, "tok-a"))[0])) == 1 and asked == [HOST]


@pytest.mark.parametrize("host", [
    "", "example.test", ".example.test", "a.acme.example.test", "acme.example.test.evil.test", "acme-example.test",
    "acme.exampleXtest", "acme.example.test..", "acme.example.test:", "acme.example.test:123456", "acme.example.test:x",
    " acme.example.test", "acme.example.test\n", "x@acme.example.test", "acme.example.test/x", "-acme.example.test",
    "acme-.example.test", "ac_me.example.test", "\u212aacme.example.test", "\uff41cme.example.test", "a" * 64 + ".example.test",
    "127.0.0.1", None, b"acme.example.test"])
def test_a_host_we_do_not_serve_is_never_looked_up(make, host):
    deps, _ = make()
    asked = []
    deps.resolve_tenant = lambda h: asked.append(h) or "t_acme"
    deps.updates = cfg_for(FakeFeed([note(1)]))
    assert connect(deps, host, "tok-a").status == 401 and asked == []


@pytest.mark.parametrize("domain", ["", None, "Example.test", ".example.test", "example.test.", "example.test:443"])
def test_without_a_plain_product_domain_the_route_is_off(make, domain):
    deps, _ = make()
    deps.updates = cfg_for(FakeFeed(), product_domain=domain)
    assert connect(deps, HOST, "tok-a").status == 404
