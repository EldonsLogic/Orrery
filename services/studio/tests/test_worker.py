"""WEB-062: 16 slow visitors cannot stop the online demo. Runs the container's own command on this machine, no Docker."""
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

from services.studio import _paths as P

COMMAND = re.search(r'"exec (gunicorn .*)"\]', (P.REPO / "services/studio/Dockerfile").read_text(encoding="utf-8")).group(1)


def test_the_container_starts_the_worker_that_limits_slow_visitors():
    assert "--worker-class services.studio.worker.Worker " in COMMAND and "--keep-alive 0 " in COMMAND


@pytest.fixture()
def port(tmp_path):
    pytest.importorskip("gunicorn")
    (tmp_path / "out" / "demo").mkdir(parents=True)
    (tmp_path / "out" / "demo" / "index.html").write_text("demo")
    (tmp_path / "out" / "_next").mkdir()
    (tmp_path / "out" / "_next" / "big.js").write_bytes(b"1" * 20_000_000)
    (tmp_path / "conf.py").write_text(  # the same limits, shorter
        "from services.studio import online, worker\n"
        "worker.HEADER_SECONDS = worker.SEND_SECONDS = online.BODY_SECONDS = 1\nworker.CLOSE_SECONDS = 0.5\n")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    flags = shlex.split(COMMAND.replace("0.0.0.0:${PORT}", f"127.0.0.1:{port}").replace("--worker-tmp /dev/shm ", ""))[1:]
    server = subprocess.Popen([sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "conf.py"), *flags], cwd=P.REPO, env={
        **os.environ, "DEMO_ORIGIN": f"http://127.0.0.1:{port}", "DEMO_PASSCODE": "correct-horse-battery", "DEMO_SECRET": "s" * 32,
        "DEMO_DB": str(tmp_path / "d.sqlite"), "DEMO_STATIC": str(tmp_path / "out")}, stderr=subprocess.DEVNULL)
    try:
        assert _healthy(port, 20)
        yield port
    finally:
        server.terminate()
        server.wait(40)


def _healthy(port, seconds) -> bool:
    until, opener = time.monotonic() + seconds, urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.monotonic() < until:
        try:
            with opener.open(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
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
def test_sixteen_slow_visitors_do_not_stop_the_demo(port, first, trickle):
    stop, origin = threading.Event(), f"http://127.0.0.1:{port}"
    opening = first.format(host=f"Host: 127.0.0.1:{port}\r\n", origin=origin).encode()
    visitors = []
    for _ in range(16):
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
