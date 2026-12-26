"""SEC-009, ADR-0156: the Valkey adapter. The first half needs only the `valkey` package. The second half runs against
real servers, in .github/workflows/limit-store.yml, where REQUIRE_LIMIT_STORE=1 turns a skip into a failure."""
import json
import os
import re
import secrets
import socket
import socketserver
import ssl
import subprocess
import threading
import time
import traceback
from types import SimpleNamespace

import pytest

from counter_store_contract import Bench, CounterStoreContract, in_a_fork, key
from runtime import RateLimited, RateRule, valkeystore
from runtime.sharedlimit import TENANT_WORKERS, Owed, SharedRateLimiter, StoreFault, Window
from runtime.valkeystore import PROBE, SCRIPT, ValkeyCounterStore, ValkeySettings

REQUIRED = os.environ.get("REQUIRE_LIMIT_STORE") == "1"
if not REQUIRED:
    pytest.importorskip("valkey", reason="pip install -r services/operate/requirements-limit-store.txt")
import valkey  # noqa: E402
from valkey.crc import key_slot  # noqa: E402

USER, PASSWORD = "limits", "ci_throwaway_not_a_secret"
WAIT = 0.3


def settings(port, host="127.0.0.1", tls=False, password=PASSWORD, **kw):
    return ValkeySettings(host, port, lambda: (USER, password), enabled=True, tls=tls, **kw)


def fault(call, *args) -> str:
    with pytest.raises(StoreFault) as got:
        call(*args)
    text = "".join(traceback.format_exception(got.value)) + repr(got.value)
    assert PASSWORD not in text and "127.0.0.1" not in text and "localhost" not in text
    return got.value.reason


def one(k=None, limit=9, window_s=60.0):
    return (Window(k or key(), window_s, limit),)


def opened(store) -> list:
    """Every connection the store opens from now on. They are held here, so none is closed for want of an owner."""
    made, make = [], store._make

    def keep(**given):
        made.append(make(**given))
        return made[-1]
    store._make = keep
    return made


# ---- without a server ------------------------------------------------------------------------------------------
GOOD = b"*4\r\n:1\r\n:0\r\n:1\r\n:0\r\n"  # one window: recorded, a memory of 0 s, one hit, no wait


class Stub(socketserver.ThreadingTCPServer):
    """Accepts, says `hello` to the sign-in when `polite`, and then `answer` to each question: at first nothing at all.
    With `drip` it says everything one byte at a time, that many seconds apart. One that `leaves` answers once."""
    daemon_threads = allow_reuse_address = True

    def __init__(self, polite=True, context=None, answer=b""):
        self.polite, self.context, self.got, self.open, self.most = polite, context, b"", {}, {}
        self.answer, self.drip, self.connections, self.lock = answer, 0.0, 0, threading.Lock()
        self.hello, self.leaves = b"+OK\r\n", False
        super().__init__(("127.0.0.1", 0), self.Handler)
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    def handle_error(self, *_):
        pass

    class Handler(socketserver.BaseRequestHandler):
        def say(self, sock, words):
            for piece in [words[i:i + 1] for i in range(len(words))] if self.server.drip else [words]:
                sock.sendall(piece)
                time.sleep(self.server.drip)

        def handle(self):
            s, sock, tenant = self.server, self.request, None
            with s.lock:
                s.connections += 1
            if s.context:
                sock = s.context.wrap_socket(sock, server_side=True)
            try:
                while data := sock.recv(65536):
                    s.got += data
                    if b"AUTH" in data and s.polite:
                        self.say(sock, s.hello)
                    if m := re.search(rb"\{([0-9a-f]{32})\}", data):
                        tenant = m[1].decode()
                        with s.lock:
                            s.open[tenant] = s.open.get(tenant, 0) + 1
                            s.most[tenant] = max(s.most.get(tenant, 0), s.open[tenant])
                        self.say(sock, s.answer)
                        if s.leaves:
                            return
            finally:
                if tenant:
                    with s.lock:
                        s.open[tenant] -= 1


@pytest.fixture
def stub():
    made = []

    def make(**kw):
        made.append(Stub(**kw))
        return made[-1]
    yield make
    for s in made:
        s.shutdown()
        s.server_close()


def test_it_is_off_unless_switched_on_and_has_no_default_address():
    assert fault(ValkeyCounterStore, ValkeySettings("127.0.0.1", 6379, lambda: ("", ""))) == "off"
    assert fault(ValkeyCounterStore, ValkeySettings("127.0.0.1", 6379, lambda: ("", ""), enabled="yes")) == "off"
    assert fault(ValkeyCounterStore, settings(6379, host="")) == "setup"
    with pytest.raises(TypeError):
        ValkeySettings(enabled=True)


@pytest.mark.parametrize("host", ["10.0.0.5", "localhost", "LOCALHOST", "localhost.", "127.0.0.2", "127.1", "[::1]"])
def test_without_tls_only_the_two_addresses_of_this_machine_are_accepted(host):
    assert fault(ValkeyCounterStore, settings(6379, host=host)) == "needs_tls"
    assert host not in repr(settings(6379, host=host, tls=True))
    for here in ("127.0.0.1", "::1"):
        ValkeyCounterStore(settings(6379, host=here))


@pytest.mark.parametrize("polite", [False, True])
def test_a_server_that_never_answers_is_given_up_in_time(stub, polite):
    store = ValkeyCounterStore(settings(stub(polite=polite).server_address[1]))
    made, start = opened(store), time.monotonic()
    assert fault(store.take, one(), "a", (), WAIT) == "timeout"
    assert WAIT - 0.05 <= time.monotonic() - start < WAIT + 0.5 and store._idle == []
    assert [conn._sock for conn in made] == [None]  # closed at once


def test_half_an_answer_holds_no_call_for_the_time_the_check_may_take(stub):
    server = stub(answer=GOOD)
    store = ValkeyCounterStore(settings(server.server_address[1]))
    store.check()  # opens a connection on which each step may take five seconds
    server.answer = GOOD[:3]
    start = time.monotonic()
    assert fault(store.take, one(), "a", (), WAIT) == "timeout"
    assert time.monotonic() - start < 2 * WAIT + 0.5


@pytest.mark.parametrize("what", ["sign-in", "answer"])
def test_words_that_come_byte_by_byte_hold_no_call_beyond_its_time(stub, what):
    server = stub(answer=GOOD)
    store = ValkeyCounterStore(settings(server.server_address[1]))
    if what == "answer":
        store.take(one(), "a", (), WAIT)
    server.hello, server.drip = b"+" + b"O" * 17 + b"\r\n", WAIT / 2  # each byte in time, all 20 in three seconds
    start = time.monotonic()
    assert fault(store.take, one(), "b", (), WAIT) == "timeout"
    assert time.monotonic() - start < 2 * WAIT + 0.5 and store._idle == []


def test_a_connection_serves_every_call_that_may_take_at_least_as_long(stub):
    server = stub(answer=GOOD)
    store = ValkeyCounterStore(settings(server.server_address[1]))
    for hit, timeout_s in (("a", WAIT), ("b", WAIT), ("c", 4 * WAIT)):
        store.take(one(), hit, (), timeout_s)
    assert server.connections == 1


def test_a_connection_without_work_for_a_minute_is_replaced(stub, monkeypatch):
    """A network on the way may have dropped it, and says so to nobody."""
    server, ahead = stub(answer=GOOD), [0]
    store = ValkeyCounterStore(settings(server.server_address[1]))
    made = opened(store)
    monkeypatch.setattr(valkeystore, "time", SimpleNamespace(monotonic=lambda: time.monotonic() + ahead[0]))
    for seconds, expected in ((0, 1), (50, 1), (100, 1), (170, 2)):  # without work for 50, 50 and 70 seconds
        ahead[0] = seconds
        store.take(one(), "a", (), WAIT)
        assert server.connections == expected
    assert made[0]._sock is None and made[1]._sock is not None


def test_a_connection_the_server_closed_is_replaced_also_after_the_time_of_its_last_call(stub):
    server = stub(answer=GOOD)
    server.leaves, store = True, ValkeyCounterStore(settings(server.server_address[1]))
    store.take(one(), "a", (), WAIT)
    time.sleep(WAIT + 0.1)
    assert store.take(one(), "b", (), WAIT).recorded and server.connections == 2


def test_the_system_watches_an_open_connection(stub):
    store = ValkeyCounterStore(settings(stub(answer=GOOD).server_address[1]))
    made = opened(store)
    store.take(one(), "a", (), WAIT)
    assert made[0]._sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0


def test_a_forked_process_has_free_slots_and_its_own_connection(stub):
    server, w = stub(answer=GOOD), one()
    store, tenant = ValkeyCounterStore(settings(server.server_address[1])), w[0].key.split(".")[0]
    store.take(w, "a", (), 1.0)
    assert all(store._slots.take(tenant, 1.0) for _ in range(TENANT_WORKERS))  # calls that are out at that moment
    assert in_a_fork(lambda: store.take(w, "b", (), 1.0).recorded)
    assert server.connections == 2
    [store._slots.give(tenant) for _ in range(TENANT_WORKERS)]
    store.take(w, "c", (), 1.0)
    assert server.connections == 2  # the first process still has the one it opened


def test_a_call_that_waits_for_a_connection_asks_nothing_after_close(stub):
    server, w, got = stub(answer=GOOD), one(), []
    store, tenant = ValkeyCounterStore(settings(server.server_address[1])), w[0].key.split(".")[0]
    assert all(store._slots.take(tenant, 1.0) for _ in range(TENANT_WORKERS))
    t = threading.Thread(target=lambda: got.append(fault(store.take, w, "a", (), 5.0)))
    t.start()
    while not store._slots._waiting:
        time.sleep(0.005)
    store.close()
    [store._slots.give(tenant) for _ in range(TENANT_WORKERS)]
    t.join(20)
    assert got == ["closed"] and server.connections == 0 and store._slots._used == {}


def test_nobody_there():
    with socket.socket() as s:  # bound, not listening
        s.bind(("127.0.0.1", 0))
        assert fault(ValkeyCounterStore(settings(s.getsockname()[1])).take, one(), "a", (), WAIT) == "unreachable"


def test_a_password_service_that_fails_says_nothing_about_the_password(stub):
    def broken():
        raise ValueError(f"no access to {PASSWORD}")
    store = ValkeyCounterStore(ValkeySettings("127.0.0.1", stub().server_address[1], broken, enabled=True, tls=False))
    assert fault(store.take, one(), "a", (), WAIT) == "error"


def test_one_tenant_holds_two_connections_and_leaves_the_others_theirs(stub):
    server = stub()
    store = ValkeyCounterStore(settings(server.server_address[1]))
    a, b, reasons = key(), key(), []
    ts = [threading.Thread(target=lambda: reasons.append(fault(store.take, one(a), "x", (), 1.0))) for _ in range(20)]
    [t.start() for t in ts]
    time.sleep(0.2)
    assert fault(store.take, one(b), "x", (), WAIT) == "timeout"  # it got through to the server at once
    [t.join(20) for t in ts]
    assert server.most == {a.split(".")[0]: TENANT_WORKERS, b.split(".")[0]: 1}
    assert sorted(set(reasons)) == ["busy", "timeout"]


def test_the_log_names_the_reason_and_no_address_key_or_password(caplog):
    caplog.set_level("DEBUG")
    store = ValkeyCounterStore(settings(1))
    lim = SharedRateLimiter(time.monotonic, store, 2, b"s" * 32, (RateRule("turn", "user", 60, 4),))
    lim.admit("turn", "t_acme", "u_1")  # the server's own share
    assert "reason=unreachable servers=2" in caplog.text
    for word in ("127.0.0.1", PASSWORD, "t_acme", "u_1", "s" * 32):
        assert word not in caplog.text


def test_no_way_to_the_store_does_not_read_as_too_fast():
    class Busy:
        def take(self, *_):
            raise StoreFault("busy")
    lim = SharedRateLimiter(time.monotonic, Busy(), 4, b"s" * 32, (RateRule("turn", "user", 60, 4),))
    lim.admit("turn", "t_acme", "u_1")  # the share
    with pytest.raises(RateLimited) as got:
        lim.admit("turn", "t_acme", "u_1")
    assert got.value.reason == "store_error"


@pytest.mark.parametrize("host, trusted, arrives", [
    ("localhost", False, False),   # nobody we trust signed it
    ("127.0.0.1", True, False),    # signed, but for another name
    ("localhost", True, True)])
def test_the_password_goes_only_to_the_server_we_mean(stub, tmp_path, host, trusted, arrives):
    cert, private = str(tmp_path / "cert.pem"), str(tmp_path / "private.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost", "-keyout", private, "-out", cert],
                   check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, private)
    server = stub(context=context)
    store = ValkeyCounterStore(settings(server.server_address[1], host=host, tls=True,
                                        ca_file=cert if trusted else None))
    assert fault(store.take, one(), "a", (), 1.0) == ("timeout" if arrives else "unreachable")
    assert (PASSWORD.encode() in server.got) is arrives


# ---- against real servers --------------------------------------------------------------------------------------
RIGHTS = ("reset on >" + PASSWORD + " ~{*}.* ~limits:memory -@all +eval +info +time +hmget +hset +del +zadd "
          "+zremrangebyscore +zcard +zrange +pexpireat").split()


class Server:
    def __init__(self, name):
        self.port = int(os.environ[name])
        self.admin = valkey.Valkey("127.0.0.1", self.port, password=PASSWORD, decode_responses=True)
        self.ready()

    def ready(self):
        """Up, with a user that may do only what the script does."""
        for _ in range(100):
            try:
                self.admin.ping()
                break
            except valkey.ConnectionError:
                time.sleep(0.2)
        self.admin.execute_command("ACL", "SETUSER", USER, *RIGHTS)

    def store(self):
        return ValkeyCounterStore(settings(self.port))


@pytest.fixture
def server():
    if not REQUIRED and "LIMIT_STORE_PORT" not in os.environ:
        pytest.skip("no server: see .github/workflows/limit-store.yml")
    return Server("LIMIT_STORE_PORT")


def stored(k):
    tenant, counter = k.split(".")
    return f"{{{tenant}}}.{counter}"


class TestContract(CounterStoreContract):
    @pytest.fixture
    def bench(self, server):
        return Bench(server.store, time.sleep, lambda k: server.admin.exists(stored(k)) == 1, server.admin.flushall)


def test_all_keys_of_a_tenant_are_in_one_slot(server):
    tenant = secrets.token_hex(16)
    a, b = (f"{tenant}.{secrets.token_hex(16)}" for _ in range(2))
    server.admin.flushall()
    server.store().take(one(a) + one(b), "x", (Owed(a, 60.0, "y", 1.0),), 1.0)
    assert set(server.admin.keys()) == {"limits:memory", stored(a), stored(b)}
    assert key_slot(stored(a).encode()) == key_slot(stored(b).encode())


def test_a_server_that_may_throw_counters_out_is_refused_and_starts_its_memory_again(server):
    store, w = server.store(), one()
    store.check()
    store.take(w, "a", (), 1.0)
    time.sleep(1.0)
    try:
        server.admin.config_set("maxmemory-policy", "volatile-lru")
        assert fault(store.check) == fault(store.take, w, "b", (), 1.0) == "evicts"
    finally:
        server.admin.config_set("maxmemory-policy", "noeviction")
    after = store.take(w, "c", (), 1.0)
    assert (after.memory_s, after.counts[0][0]) == (0.0, 2)


def test_a_full_server_records_nothing_and_says_so(server):
    store, w = server.store(), one()
    store.take(w, "a", (), 1.0)
    before = server.admin.config_get("maxmemory")["maxmemory"]
    try:
        server.admin.config_set("maxmemory", 1)
        assert fault(store.take, w, "b", (Owed(w[0].key, 60.0, "y", 1.0),), 1.0) == "full"
    finally:
        server.admin.config_set("maxmemory", before)
    assert store.take(w, "c", (), 1.0).counts[0][0] == 2


def test_a_server_without_a_memory_limit_is_refused(server):
    """It could never say that it is full: the system would end it instead."""
    store, w = server.store(), one()
    store.take(w, "a", (), 1.0)
    before = server.admin.config_get("maxmemory")["maxmemory"]
    try:
        server.admin.config_set("maxmemory", 0)
        assert fault(store.check) == fault(store.take, w, "b", (), 1.0) == "no_memory_limit"
    finally:
        server.admin.config_set("maxmemory", before)
    assert store.take(w, "c", (), 1.0).counts[0][0] == 2


@pytest.mark.parametrize("name", ["run_id", "master_replid", "evicted_keys", "maxmemory"])
def test_a_server_that_does_not_say_what_the_script_must_know_is_refused(server, monkeypatch, name):
    """As a managed service might: here the script asks a real server for a line it does not have."""
    assert SCRIPT.count(f"field('{name}')") == 1
    monkeypatch.setattr(valkeystore, "SCRIPT", SCRIPT.replace(f"field('{name}')", "field('not_there')"))
    assert fault(server.store().check) == "unknown_server"


def test_counters_thrown_out_while_nobody_looked_start_the_memory_again(server):
    store, w = server.store(), one()
    store.take(w, "a", (), 1.0)
    before = server.admin.config_get("maxmemory")["maxmemory"]
    try:
        server.admin.config_set("maxmemory-policy", "volatile-lru")
        server.admin.config_set("maxmemory", 1)
        for _ in range(50):
            if not server.admin.exists(stored(w[0].key)):
                break
            time.sleep(0.1)
    finally:
        server.admin.config_set("maxmemory", before)
        server.admin.config_set("maxmemory-policy", "noeviction")
    assert server.admin.exists("limits:memory") == 1  # it has no end time, so it stayed and still claims a long memory
    after = store.take(w, "b", (), 1.0)
    assert (after.memory_s, after.counts[0][0]) == (0.0, 1)


def test_a_hit_sent_again_keeps_its_first_time(server):
    store, w = server.store(), one()
    store.take(w, "a", (), 1.0)
    first = server.admin.zscore(stored(w[0].key), "a")
    time.sleep(0.1)
    store.take(w, "a", (), 1.0)
    assert server.admin.zscore(stored(w[0].key), "a") == first
    owed = (Owed(w[0].key, 60.0, "x", 1.0),)
    store.take((), "", owed, 1.0)
    first = server.admin.zscore(stored(w[0].key), "x")
    time.sleep(0.1)
    store.take((), "", owed, 1.0)
    assert server.admin.zscore(stored(w[0].key), "x") == first


def test_the_time_limit_is_that_of_the_call_not_of_the_open_connection(server):
    store = server.store()
    store.take(one(), "x", (), WAIT)
    server.admin.client_pause(700, all=True)
    assert store.take(one(), "y", (), 5.0).recorded  # longer than the connection was opened for
    server.admin.client_pause(1500, all=True)
    start = time.monotonic()
    assert fault(store.take, one(), "a", (), WAIT) == "timeout" and time.monotonic() - start < 1.0
    time.sleep(1.5)
    assert store.take(one(), "b", (), 1.0).counts[0][0] == 1  # not the late answer to "a"


def test_the_wait_counts_every_hit_over_the_limit(server):
    store, w = server.store(), one(limit=1)
    store.take(w, "a", (), 1.0)
    full = store.take(w, "b", (Owed(w[0].key, 60.0, "x", 30.0),), 1.0)  # "x" leaves in 30 s, but "a" only in 60
    assert full.counts[0][0] == 2 and 55 < full.counts[0][1] <= 60


def test_a_process_never_uses_the_connection_of_another(server):
    store = server.store()
    store.check()
    (parent, _), = store._idle
    parent.pid = -1  # as a forked process finds it
    made = opened(store)
    store.check()
    assert len(made) == 1 and parent._sock is None


def test_a_server_clock_set_back(server):
    store, w = server.store(), one()
    store.take(w, "a", (), 1.0)
    time.sleep(1.0)
    ahead = int(server.admin.hget("limits:memory", "last"))
    server.admin.hset("limits:memory", "last", ahead + 3_000_000)  # a little: time stands still until it is there
    server.admin.zadd(stored(w[0].key), {"soon": ahead + 2_000_000})  # so a hit from just before the step still counts
    kept = store.take(w, "b", (), 1.0)
    assert kept.memory_s >= 1.0 and kept.counts[0][0] == 3
    server.admin.hset("limits:memory", "last", ahead + 3_600_000_000)  # an hour: hits from later go, and it says so
    server.admin.zadd(stored(w[0].key), {"later": ahead + 3_600_000_000})
    again = store.take(w, "c", (), 1.0)
    assert again.memory_s == 0.0 and server.admin.zscore(stored(w[0].key), "later") is None


def test_a_wrong_password_and_a_user_with_too_few_rights(server):
    wrong = ValkeyCounterStore(settings(server.port, password="example_wrong_password"))
    assert fault(wrong.take, one(), "a", (), 1.0) == "sign_in"
    server.admin.execute_command("ACL", "SETUSER", USER, "-info")
    assert fault(server.store().take, one(), "a", (), 1.0) in ("sign_in", "error")


@pytest.mark.parametrize("why", ["full", "not_primary", "evicts", "sign_in"])
def test_a_real_refusal_gives_the_share_and_is_handed_over_later(server, caplog, why):
    """The limiter on a server that really refuses: each server's share, the reason in the log, nothing lost."""
    admin, word = server.admin, [PASSWORD]
    asked = ValkeySettings("127.0.0.1", server.port, lambda: (USER, word[0]), enabled=True, tls=False)
    store = ValkeyCounterStore(asked)
    lim = SharedRateLimiter(time.monotonic, store, 2, secrets.token_bytes(32), (RateRule("turn", "user", 60, 4),),
                            wait_s=2.0, sync_every_s=3600.0, rest_s=0)
    before = admin.config_get("maxmemory")["maxmemory"]
    try:
        if why == "full":
            admin.config_set("maxmemory", 1)
        elif why == "not_primary":
            admin.execute_command("REPLICAOF", "127.0.0.1", 1)  # a copy of a server that is not there
        elif why == "evicts":
            admin.config_set("maxmemory-policy", "allkeys-lru")
        else:
            word[0] = "example_wrong_password"
        for _ in range(2):
            lim.admit("turn", "t_a", "u_1")
        with pytest.raises(RateLimited) as got:
            lim.admit("turn", "t_a", "u_1")
        assert got.value.reason == "user_limit" and f"reason={why} servers=2" in caplog.text
        assert lim.sync() is False
    finally:
        admin.execute_command("REPLICAOF", "NO", "ONE")
        admin.config_set("maxmemory", before)
        admin.config_set("maxmemory-policy", "noeviction")
        word[0] = PASSWORD
    assert lim.sync() is True
    assert admin.zcard(stored(lim._key(lim.rules[0], "t_a", "u_1"))) == 2
    lim.close()
    store.close()


def test_close_ends_every_connection_also_the_one_in_use(server):
    store = server.store()
    store.check()
    (conn, _), = store._idle
    server.admin.client_pause(700, all=True)
    call = threading.Thread(target=store.take, args=(one(), "a", (), 5.0))
    call.start()
    while store._idle:
        time.sleep(0.001)
    store.close()
    assert conn._sock is not None  # the call that is out still gets its answer
    call.join(20)
    assert conn._sock is None and store._idle == []
    assert fault(store.check) == "closed" and store._idle == []

    store = server.store()
    store.check()
    (conn, _), = store._idle
    store.close()
    assert conn._sock is None


@pytest.mark.parametrize("right", [r[1:] for r in RIGHTS if r[0] == "+" and r != "+del"])  # "del": wrong policy only
def test_the_check_finds_a_user_without_a_right_that_counting_needs(server, right):
    server.admin.execute_command("ACL", "SETUSER", USER, "-" + right)
    try:
        assert fault(server.store().check) in ("sign_in", "error")
    finally:
        server.ready()
    server.store().check()


def test_the_check_finds_a_server_that_is_split_over_machines(server):
    """One server in cluster mode refuses keys of two parts in one step, as many would."""
    split = Server("LIMIT_STORE_SPLIT_PORT")
    for _ in range(100):
        try:
            split.admin.execute_command("CLUSTER ADDSLOTSRANGE", 0, 16383)
        except valkey.ResponseError:  # it has them already
            pass
        try:
            split.admin.set("up", 1)
            break
        except valkey.ResponseError:
            time.sleep(0.1)
    store = split.store()
    store.take((), "", (), 5.0)  # the memory key alone is no proof
    assert fault(store.check) == fault(store.take, one(), "a", (), 5.0) == "error"


def test_the_check_counts_for_no_company_and_leaves_nothing(server):
    server.store().check()
    server.store().check()  # a second host that starts at the same time
    assert PROBE.key == "0" * 32 + "." + "0" * 32 and server.admin.zcard(stored(PROBE.key)) == 1
    assert key_slot(stored(PROBE.key).encode()) != key_slot(b"limits:memory")
    time.sleep(1.2)
    assert server.admin.keys("*" + "0" * 32 + "*") == []


def test_a_restart_with_its_data_saved_starts_the_memory_again(server):
    store, w = server.store(), one(window_s=600.0)
    store.take(w, "a", (), 1.0)
    time.sleep(1.0)
    subprocess.run(["docker", "restart", os.environ["LIMIT_STORE_CONTAINER"]], check=True, capture_output=True)
    server.ready()
    after = store.take(w, "b", (), 1.0)  # the open connection is gone too; the hit from before is still there
    assert (after.memory_s, after.counts[0][0]) == (0.0, 2)


@pytest.fixture
def copy(server):
    """A second server. Afterwards both are primaries again."""
    copy = Server("LIMIT_STORE_COPY_PORT")
    for s in (copy, server):
        s.admin.config_set("masterauth", PASSWORD)
        s.admin.config_set("repl-diskless-sync-delay", 0)
    yield copy
    for s in (copy, server):
        s.admin.execute_command("REPLICAOF", "NO", "ONE")


def follow(server, peer):
    """Make `server` a copy of the one named `peer`, and wait until it has the data."""
    server.admin.execute_command("REPLICAOF", os.environ[peer], 6379)
    for _ in range(100):
        if server.admin.info("replication").get("master_link_status") == "up":
            return
        time.sleep(0.2)
    pytest.fail("the copy never got its data")


def test_a_primary_that_was_a_copy_for_a_while_starts_its_memory_again(server, copy):
    """It took a hit while the other one was primary already, and lost it when it became a copy. The process is the
    same one and threw nothing out, so only the id of its replication history tells."""
    store, w = server.store(), one(window_s=600.0)
    store.take(w, "a", (), 1.0)
    follow(copy, "LIMIT_STORE_PEER")
    store.take(w, "b", (), 1.0)  # with the id the server took when it got its first copy
    for _ in range(100):
        if copy.admin.zcard(stored(w[0].key)) == 2:
            break
        time.sleep(0.05)
    time.sleep(1.0)
    before = server.admin.info()
    copy.admin.execute_command("REPLICAOF", "NO", "ONE")
    assert store.take(w, "lost", (), 1.0).memory_s >= 1.0  # it does not know of the other one yet
    follow(server, "LIMIT_STORE_COPY_PEER")
    server.admin.execute_command("REPLICAOF", "NO", "ONE")
    now, life = server.admin.info(), server.admin.hget("limits:memory", "life")
    assert [now[n] for n in ("run_id", "evicted_keys")] == [before[n] for n in ("run_id", "evicted_keys")]
    assert now["run_id"] in life and now["master_replid"] not in life  # what "b" left there came back from the copy
    after = store.take(w, "c", (), 1.0)
    assert (after.memory_s, after.counts[0][0]) == (0.0, 3)


def test_a_copy_is_refused_until_it_takes_over_and_then_starts_its_memory_again(server, copy):
    w = one(window_s=600.0)
    old, new = server.store(), copy.store()
    old.take(w, "a", (), 1.0)
    follow(copy, "LIMIT_STORE_PEER")
    assert copy.admin.exists(stored(w[0].key))
    assert fault(new.take, w, "b", (), 1.0) == "not_primary"
    copy.admin.execute_command("REPLICAOF", "NO", "ONE")
    after = new.take(w, "c", (), 1.0)
    assert (after.memory_s, after.counts[0][0]) == (0.0, 2)
    server.admin.execute_command("REPLICAOF", os.environ["LIMIT_STORE_COPY_PEER"], 6379)
    assert fault(old.take, w, "d", (), 1.0) == "not_primary"  # on the connection it had open


def test_the_script_is_one_call_with_plain_numbers(server):
    """What the adapter sends, read by the server itself: no tenant, user or text, only digests, ids and numbers."""
    k = key()
    raw = server.admin.eval(SCRIPT, 2, "limits:memory", stored(k),
                            json.dumps({"hit": "x", "spans": [60_000_000], "limits": [1], "owed": []}))
    assert raw[0] == 1 and raw[2:] == [1, 0] and all(type(n) is int for n in raw)
