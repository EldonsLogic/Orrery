"""WEB-062: as many slow visitors as it has threads cannot stop the online demo. Runs the container's own command on this machine, no Docker."""
import errno
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from services.studio import _paths as P
from services.studio import check_proxy, online, pace

COMMAND = re.search(r'"exec (gunicorn .*)"\]', (P.REPO / "services/studio/Dockerfile").read_text(encoding="utf-8")).group(1)
THREADS = int(re.search(r"--threads (\d+) ", COMMAND).group(1))


def test_the_container_starts_the_worker_that_limits_slow_visitors():
    assert "--worker-class services.studio.worker.Worker " in COMMAND and "--keep-alive 0 " in COMMAND


def test_the_process_that_answers_opens_the_database_itself():
    """With --preload the main process would open it, and the lock on the file would not be the worker's."""
    assert "--workers 1 " in COMMAND and "--preload" not in COMMAND


def test_the_health_check_the_pages_and_signing_in_always_have_threads():
    assert THREADS >= pace.ALL_AT_ONCE + pace.MESSAGES_AT_ONCE + 12


def test_the_limits_of_a_slow_visitor_are_the_ones_the_readme_names_and_the_check_goes_beyond_them():
    """The other tests here make them shorter, so without this one a limit of 500 seconds would pass."""
    pytest.importorskip("gunicorn")
    from services.studio import worker
    found = worker.HEADER_SECONDS, online.BODY_SECONDS, worker.SEND_SECONDS, worker.CLOSE_SECONDS
    assert found == (5, 15, 30, 2)
    readme = re.sub(r"\s+", " ", (P.REPO / "services/studio/README.md").read_text(encoding="utf-8"))
    assert "holds a thread: {} seconds for headers, {} for a body, {} for a reply that is not read, {} to hang up.".format(*found) in readme
    for limit, over in zip(found, (check_proxy.HEADERS_OVER, check_proxy.BODY_OVER, check_proxy.REPLY_AFTER)):
        assert limit < over


def test_a_short_answer_does_not_wait_behind_long_calculations(monkeypatch):
    pytest.importorskip("gunicorn")
    from services.studio import worker
    before = sys.getswitchinterval()
    monkeypatch.setattr(worker.ThreadWorker, "init_process", lambda self: None)
    try:
        worker.Worker.init_process(object.__new__(worker.Worker))
        assert sys.getswitchinterval() <= 0.001
    finally:
        sys.setswitchinterval(before)


PASSCODE = "correct-horse-battery"
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # whatever proxy this computer uses


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def port(tmp_path):
    pytest.importorskip("gunicorn")
    (tmp_path / "out" / "demo").mkdir(parents=True)
    (tmp_path / "out" / "demo" / "index.html").write_text('<script src="/_next/big.js"></script>')
    (tmp_path / "out" / "_next").mkdir()
    (tmp_path / "out" / "_next" / "big.js").write_bytes(b"1" * 2_000_000)  # more than a connection takes in unread
    # The same limits, shorter, and one size of send buffer: Linux would take all of big.js in for a visitor who does not read.
    (tmp_path / "conf.py").write_text(
        "import socket\nfrom services.studio import online, worker\n"
        "worker.HEADER_SECONDS = worker.SEND_SECONDS = online.BODY_SECONDS = 1\nworker.CLOSE_SECONDS = 0.5\n"
        "def when_ready(server):\n    for s in server.LISTENERS:\n"
        "        s.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)  # each connection starts with this\n")
    port = _free_port()
    server = _start(port, tmp_path, "log")
    try:
        assert _healthy(port, 20)
        yield port
    finally:
        server.terminate()
        server.wait(40)


def _start(port, tmp_path, log, **more):
    flags = shlex.split(COMMAND.replace("0.0.0.0:${PORT}", f"127.0.0.1:{port}").replace("--worker-tmp /dev/shm ", ""))[1:]
    with (tmp_path / log).open("wb") as err:
        return subprocess.Popen([sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "conf.py"), *flags], cwd=P.REPO, env={
            **{k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}, "DEMO_ORIGIN": f"http://127.0.0.1:{port}", "DEMO_PASSCODE": PASSCODE, "DEMO_SECRET": "a-made-up-key-for-these-tests-only",
            "DEMO_DB": str(tmp_path / "d.sqlite"), "DEMO_STATIC": str(tmp_path / "out"), "DEMO_END_DAY": "9999-12-31", **more}, stderr=err)


def _ask(port, method, path, body=None, cookie=""):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, data=None if body is None else json.dumps(body).encode(), headers={
        "Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
    with DIRECT.open(r, timeout=5) as answer:
        return json.loads(answer.read()), (answer.headers["Set-Cookie"] or "").split(";")[0]


def _signed_in(port, cookie) -> bool:
    return _ask(port, "GET", "/v1/demo/session", cookie=cookie)[0]["signedIn"]


def _healthy(port, seconds) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        try:
            with DIRECT.open(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
                return r.status == 200
        except OSError:
            time.sleep(0.1)
    return False


@pytest.mark.parametrize("first,trickle", [
    ("POST /nothing HTTP/1.1\r\n{host}Content-Length: 900\r\n\r\n", True),  # refused before its body arrives
    ("POST /v1/demo/sign-in HTTP/1.1\r\n{host}Origin: {origin}\r\nContent-Type: application/json\r\nContent-Length: 900\r\n\r\n", True),
    ("GET /healthz HTTP/1.1\r\n{host}X-A: ", True),  # headers that never end
    ("GET /_next/big.js HTTP/1.1\r\n{host}\r\n", False),  # a reply that is not read
    ("GET /healthz HTTP/1.1\r\n{host}\r\n", False),  # an answered visitor who does not hang up
], ids=["refused", "body", "headers", "unread", "stays"])
def test_a_slow_visitor_on_every_thread_does_not_stop_the_demo(port, tmp_path, first, trickle):
    stop, origin = threading.Event(), f"http://127.0.0.1:{port}"
    opening = first.format(host=f"Host: 127.0.0.1:{port}\r\n", origin=origin).encode()
    visitors = []
    for _ in range(THREADS):
        c = socket.socket()
        c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        c.connect(("127.0.0.1", port))
        c.sendall(opening)
        visitors.append(c)

    def drip():
        while not stop.wait(0.2):
            for c in visitors:
                try:
                    c.sendall(b"x")
                except OSError:
                    pass  # cut off
    t = threading.Thread(target=drip, daemon=True)
    if trickle:
        t.start()
    try:
        assert _healthy(port, 6)
    finally:
        stop.set()
        for c in visitors:
            c.close()
    log = (tmp_path / "log").read_text(encoding="utf-8")
    assert "Traceback" not in log
    assert ("reply_not_read" in log) == ("big.js" in first)


def _raw(port, sent: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), 5) as c:
        c.settimeout(5)
        c.sendall(sent)
        out = b""
        while part := c.recv(4096):
            out += part
    return out


def test_no_answer_names_the_server_program_or_repeats_what_was_sent(port, tmp_path):
    """L3: also not the answer to what is no request at all."""
    good = _raw(port, f"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
    assert good.startswith(b"HTTP/1.1 200 ") and b"\r\nDate: " in good
    for sent in (b"HELLO-karim\r\n\r\n", b"GET / HTTP/karim\r\n\r\n", b"GET / HTTP/1.1\r\nka rim: 1\r\n\r\n", b"GET /" + b"karim" * 2000 + b" HTTP/1.1\r\n\r\n"):
        got = _raw(port, sent)
        assert got.startswith(b"HTTP/1.1 400 ") and json.loads(got.partition(b"\r\n\r\n")[2]) == {"error": {"code": "invalid_request"}}, sent[:40]
        assert b"karim" not in got and b"<" not in got
        good += got
    assert b"gunicorn" not in good.lower() and b"\r\nserver:" not in good.lower()
    log = (tmp_path / "log").read_text(encoding="utf-8")
    assert log.count("request_refused ") == 4 and "karim" not in log and "127.0.0.1:" not in log.partition("Booting")[2]


def test_a_second_container_cannot_open_the_disk_and_after_the_first_ends_it_finds_every_judge(port, tmp_path):
    """One process has the file (ADR-0141). While it runs, a second container stops by itself and the judges notice nothing."""
    _, cookie = _ask(port, "POST", "/v1/demo/sign-in", {"passcode": PASSCODE})
    other = _free_port()
    second = _start(other, tmp_path, "second")
    try:
        assert second.wait(30) != 0
    finally:
        second.kill()
    assert "database is locked" in (tmp_path / "second").read_text(encoding="utf-8")
    assert _signed_in(port, cookie)
    first = int(re.search(r"Listening at: \S+ \((\d+)\)", (tmp_path / "log").read_text(encoding="utf-8"))[1])
    os.kill(first, signal.SIGTERM)  # as a host stops a container; the new one may start in the same moment
    third = _start(other, tmp_path, "third")
    try:
        assert _healthy(other, 20) and _signed_in(other, cookie)
    finally:
        third.terminate()
        third.wait(40)


def test_a_judge_whose_request_is_on_its_way_when_the_container_stops_gets_the_answer(port, tmp_path):
    """The host stops the container for a new version or setting; the main process gets the signal, as `docker stop` sends it."""
    body = json.dumps({"passcode": PASSCODE}).encode()
    main = int(re.search(r"Listening at: \S+ \((\d+)\)", (tmp_path / "log").read_text(encoding="utf-8"))[1])
    with socket.create_connection(("127.0.0.1", port), 10) as c:
        c.sendall(f"POST /v1/demo/sign-in HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                  f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body[:5])
        time.sleep(0.3)  # the service reads the body now
        os.kill(main, signal.SIGTERM)
        time.sleep(0.3)
        c.sendall(body[5:])
        got = b""
        while part := c.recv(4096):
            got += part
    assert got.startswith(b"HTTP/1.1 200 ") and b'"signedIn": true' in got
    cookie = re.search(rb"Set-Cookie: ([^;]+)", got)[1].decode()
    other = _free_port()
    after = _start(other, tmp_path, "after")
    try:
        assert _healthy(other, 20) and _signed_in(other, cookie)
    finally:
        after.terminate()
        after.wait(40)


def test_a_server_that_dies_is_started_again_and_the_judge_goes_on(port, tmp_path):
    """The container's main process starts another worker; the lock of the dead one is gone with it."""
    _, cookie = _ask(port, "POST", "/v1/demo/sign-in", {"passcode": PASSCODE})
    worker = int(re.findall(r"Booting worker with pid: (\d+)", (tmp_path / "log").read_text(encoding="utf-8"))[-1])
    os.kill(worker, signal.SIGKILL)
    until = time.monotonic() + 20
    while (tmp_path / "log").read_text(encoding="utf-8").count('"event": "started"') < 2 and time.monotonic() < until:
        time.sleep(0.1)
    assert _healthy(port, 5) and _signed_in(port, cookie)
    assert "database is locked" not in (tmp_path / "log").read_text(encoding="utf-8")


@pytest.mark.parametrize("fault,said", [
    (TimeoutError(), ["reply_not_read"]), (OSError(errno.ENOBUFS, "No buffer space available"), ["reply_not_sent ENOBUFS"]), (BrokenPipeError(errno.EPIPE, "gone"), None)])
def test_a_reply_that_cannot_be_sent_is_one_line_in_the_log(monkeypatch, fault, said):
    pytest.importorskip("gunicorn")
    from services.studio import worker

    def send(self, req, conn):
        raise fault
    monkeypatch.setattr(worker.ThreadWorker, "handle_request", send)
    lines, w = [], worker.Worker.__new__(worker.Worker)
    w.log = SimpleNamespace(warning=lambda text, *more: lines.append(text % more))
    conn = SimpleNamespace(late=SimpleNamespace(cancel=lambda: None), sock=SimpleNamespace(settimeout=lambda s: None))
    if said is None:  # gunicorn knows a visitor who left, and is silent
        with pytest.raises(BrokenPipeError):
            w.handle_request(None, conn)
    else:
        assert w.handle_request(None, conn) is False
    assert lines == (said or [])


@pytest.fixture()
def quick_check(monkeypatch):
    """The founder's check, shortened like the server's limits."""
    for name, value in {"HEADERS_OVER": 3, "BODY_OVER": 3, "REPLY_AFTER": 3, "VISITORS": 4 * THREADS, "HOLD": 3, "QUICK": 1.5}.items():
        monkeypatch.setattr(check_proxy, name, value)
    said = []
    return said, lambda port: check_proxy.check(f"http://127.0.0.1:{port}", "X-Forwarded-For", said.append)


def test_the_proxy_check_fails_without_a_proxy(port, quick_check):
    said, check = quick_check
    assert check(port) is False
    assert re.fullmatch("pass  an invented address in .*: changes nothing", said.pop(4)), said  # here the service looks at the connection, not at a header
    bodies = said.pop(5)  # one address holds eight at once, so without a proxy they stop the demo only on a slow machine
    assert "unfinished bodies" in bodies and [line[:4] for line in said[1:]] == ["FAIL"] * 6, said


def test_another_spelling_of_the_proxys_header_is_not_the_proxys(tmp_path):
    """X_Forwarded_For becomes the same name inside a server program; ours drops it. A proxy may pass it on, because it is another header."""
    pytest.importorskip("gunicorn")
    (tmp_path / "out" / "demo").mkdir(parents=True)
    (tmp_path / "out" / "demo" / "index.html").write_text("demo")
    (tmp_path / "conf.py").write_text("")
    port = _free_port()
    server = _start(port, tmp_path, "log", DEMO_IP_HEADER="X-Forwarded-For")
    try:
        assert _healthy(port, 20)
        site, said = check_proxy.Site(f"http://127.0.0.1:{port}"), []
        for n in range(11):
            said.append(check_proxy.wrong_passcode(site, f"X-Forwarded-For: 192.0.2.7\r\nX_Forwarded_For: 198.18.0.{n}\r\n"))
        assert said == ["wrong_passcode"] * 10 + ["too_many_tries"]
    finally:
        server.terminate()
        server.wait(40)


def test_the_proxy_check_passes_behind_a_proxy_that_waits_for_visitors(port, quick_check):
    said, check = quick_check
    files = {}

    class Proxy(BaseHTTPRequestHandler):
        """Takes in the whole request, then the whole reply."""
        def do_GET(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))) or None
            if self.path not in files:
                request = urllib.request.Request(f"http://127.0.0.1:{port}{self.path}", body, {
                    k: v for k, v in self.headers.items() if k in ("Origin", "Content-Type")})
                request.add_header("Host", f"127.0.0.1:{port}")
                request.add_header("Origin", f"http://127.0.0.1:{port}")
                try:
                    with DIRECT.open(request, timeout=20) as r:
                        status, reply = r.status, r.read()
                except urllib.error.HTTPError as e:
                    status, reply = e.code, e.read()
                if self.path.startswith("/_next/"):
                    files[self.path] = reply
            else:
                status, reply = 200, files[self.path]
            self.send_response(status)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)
        do_POST = do_GET

        def log_message(self, *_):
            pass

    class Server(ThreadingHTTPServer):
        request_queue_size, daemon_threads = 200, True

        def handle_error(self, *_):
            pass  # a visitor who left
    proxy = Server(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        assert check(proxy.server_port) is True, said
    finally:
        proxy.shutdown()
        proxy.server_close()
