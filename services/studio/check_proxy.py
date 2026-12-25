"""Checks the online judge demo's host before it opens (WEB-062, ADR-0141): is there a proxy in front that waits for a
slow visitor in the container's place? Run it from a founder's computer against the public address:

    python3 services/studio/check_proxy.py https://demo.example.com

1. Three slow visitors, each slower than the container allows (worker.py, BODY_SECONDS in online.py). Only a proxy that
   receives whole requests gives the slow senders an answer. It cannot show that replies are buffered: check that in the
   host's settings (README).
2. Many slow visitors of each kind at once: /healthz must keep answering quickly.

It signs in with a wrong passcode once and reads public files; it changes nothing. Standard library only."""
from __future__ import annotations

import argparse
import json
import re
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

HEADERS_OVER, BODY_OVER, REPLY_AFTER = 10, 25, 40  # seconds; the container allows 5, 15 and 30
VISITORS, HOLD, QUICK = 160, 20, 2.0  # open connections of each kind, for how long, and the slowest good /healthz


class Site:
    def __init__(self, url: str):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.path.strip("/") or u.query:
            raise ValueError("give the address judges open, for example https://demo.example.com")
        self.host, self.tls = u.hostname, u.scheme == "https"
        self.port = u.port or (443 if self.tls else 80)
        self.origin = f"{u.scheme}://{u.netloc}"
        self.common = f"Host: {u.netloc}\r\nUser-Agent: demo-proxy-check\r\nConnection: close\r\n"

    def open(self, timeout: float, slow: bool = True):
        """A slow visitor also takes in little at once, so that an unread reply stays with the server. On Linux that makes a file crawl."""
        s = socket.create_connection((self.host, self.port), timeout)
        if slow:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        return ssl.create_default_context().wrap_socket(s, server_hostname=self.host) if self.tls else s

    def get(self, path: str, timeout: float = 20) -> tuple:
        with self.open(timeout, slow=False) as s:
            s.sendall(f"GET {path} HTTP/1.1\r\n{self.common}\r\n".encode())
            return answer(s)

    def sign_in(self, body: bytes) -> bytes:
        return (f"POST /v1/demo/sign-in HTTP/1.1\r\n{self.common}Origin: {self.origin}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode()


def answer(s) -> tuple:
    """(status, body, whole): status 0 when the connection ended without an answer."""
    raw = b""
    try:
        while part := s.recv(65536):
            raw += part
    except OSError:
        pass  # cut off: judged by what arrived
    head, _, body = raw.partition(b"\r\n\r\n")
    status = re.match(rb"HTTP/1\.[01] (\d{3})", head)
    length = re.search(rb"(?i)\r\ncontent-length: *(\d+)", head)
    whole = len(body) == int(length[1]) if length else body.endswith(b"0\r\n\r\n")
    return (int(status[1]) if status else 0), body, whole


def drip(s, data: bytes, seconds: float) -> None:
    try:
        for byte in data:
            s.sendall(bytes([byte]))
            time.sleep(seconds / len(data))
    except OSError:
        pass  # cut off: the answer says so


def slow_headers(site: Site) -> bool:
    with site.open(60) as s:
        s.sendall(f"GET /healthz HTTP/1.1\r\n{site.common}X-Slow: ".encode())
        drip(s, b"x" * 20 + b"\r\n\r\n", HEADERS_OVER)
        status, body, _ = answer(s)
        return status == 200 and b'"ok"' in body


def slow_body(site: Site) -> bool:
    """The container names what is wrong with the passcode only when the whole body reached it in time."""
    body = json.dumps({"passcode": "proxy check, not a passcode"}).encode()
    with site.open(60) as s:
        s.sendall(site.sign_in(body))
        drip(s, body, BODY_OVER)
        status, reply, _ = answer(s)
        return status in (403, 429) and (b'"wrong_passcode"' in reply or b'"too_many_tries"' in reply)


def largest_file(site: Site) -> str:
    _, page, _ = site.get("/demo/")
    paths = sorted(set(re.findall(r"/_next/[\w./~%-]+\.(?:js|css)", page.decode("utf-8", "replace"))))
    if not paths:
        raise ValueError("no screens at /demo/: is this the demo's address, and is it running?")
    return max(paths, key=lambda p: len(site.get(p)[1]))


def slow_reply(site: Site, path: str) -> bool:
    with site.open(60) as s:
        s.sendall(f"GET {path} HTTP/1.1\r\n{site.common}\r\n".encode())
        time.sleep(REPLY_AFTER)
        status, _, whole = answer(s)
        return status == 200 and whole


def healthy(site: Site) -> tuple:
    start = time.monotonic()
    try:
        status = site.get("/healthz", QUICK)[0]
    except OSError:
        status = 0
    return status == 200 and time.monotonic() - start < QUICK, status


def stays_up(site: Site, first: bytes, visitors: int) -> str:
    """'' when /healthz answered quickly all the time, otherwise what happened."""
    held = []

    def arrive(_):
        try:
            s = site.open(5)
            held.append(s)
            s.sendall(first)
        except OSError:
            pass  # the proxy's own limit; /healthz below decides
    try:
        with ThreadPoolExecutor(32) as pool:
            list(pool.map(arrive, range(visitors)))
        if visitors and len(held) < visitors // 2:
            return f"only {len(held)} of {visitors} connections opened, too few to tell"
        until = time.monotonic() + HOLD
        while time.monotonic() < until:
            ok, status = healthy(site)
            if not ok:
                return f"/healthz answered {status}" if status else f"/healthz gave no answer within {QUICK:g} seconds"
            time.sleep(0.5)
        return ""
    finally:
        for s in held:
            s.close()


def check(url: str, say=print) -> bool:
    site = Site(url)
    if not healthy(site)[0]:
        say("FAIL  /healthz does not answer now, before any slow visitor")
        return False
    path = largest_file(site)
    say(f"Three slow visitors, about {max(HEADERS_OVER, BODY_OVER, REPLY_AFTER)} seconds ...")
    with ThreadPoolExecutor(3) as pool:
        jobs = {"slow headers": pool.submit(slow_headers, site), "slow body": pool.submit(slow_body, site),
                "reply read late": pool.submit(slow_reply, site, path)}
    good = True
    for name, job in jobs.items():
        passed = job.exception() is None and job.result()
        good = good and passed
        say(f"{'pass' if passed else 'FAIL'}  {name}: {'answered in full' if passed else 'cut off, or refused'}")
    for name, first in (("unfinished headers", f"GET /healthz HTTP/1.1\r\n{site.common}X-Slow: ".encode()),
                        ("unfinished bodies", site.sign_in(b"x" * 900) + b"x"),
                        ("unread replies", f"GET {path} HTTP/1.1\r\n{site.common}\r\n".encode())):
        problem = stays_up(site, first, VISITORS)
        good = good and not problem
        say(f"{'FAIL' if problem else 'pass'}  {VISITORS} {name} at once: {problem or '/healthz stayed quick'}")
    say("PASS: the proxy waits for slow requests. Now check response buffering, the connection cap and the container's own "
        "address by hand (README)." if good else "FAIL: do not open the demo at this address.")
    return good


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", help="the demo's public address, the same as DEMO_ORIGIN")
    ap.add_argument("--watch", action="store_true", help="only watch /healthz for five minutes, from a second network")
    args = ap.parse_args()
    if args.watch:
        HOLD = 300
        trouble = stays_up(Site(args.url), b"", 0)
        print(f"FAIL: {trouble}" if trouble else "PASS: /healthz stayed quick")
        sys.exit(1 if trouble else 0)
    sys.exit(0 if check(args.url) else 1)
