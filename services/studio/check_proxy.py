"""Checks the online judge demo's host before it opens (WEB-062, ADR-0141): is there a proxy in front that waits for a
slow visitor in the container's place? Run it from a founder's computer against the public address, with the name in DEMO_IP_HEADER:

    python3 services/studio/check_proxy.py https://demo.example.com --ip-header X-Forwarded-For

1. Three slow visitors, each slower than the container allows (worker.py, BODY_SECONDS in online.py). Only a proxy that
   receives whole requests gives the slow senders an answer. It cannot show that replies are buffered: check that in the
   host's settings (README).
2. Wrong passcodes, each with another invented address in the headers: the service must count them all as this network's own.
3. Many slow visitors of each kind at once: /healthz must keep answering quickly.
4. Then it asks you to change to a second network (a phone without Wi-Fi) and back. One wrong passcode there must not be counted
   with these, and back on the first network one more must still be refused. That shows that the count was there all the time: no
   restart of the service and no quarter of an hour that is over can look like a second visitor.

It says PASS only when all four are shown. It types up to 14 wrong passcodes and reads public files; it changes nothing. For a quarter of an hour after it, only the right
passcode is taken from this network. Standard library only."""
from __future__ import annotations

import argparse
import json
import random
import re
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

HEADERS_OVER, BODY_OVER, REPLY_AFTER = 10, 25, 40  # seconds; the container allows 5, 15 and 30
TRIES = 10  # wrong passcodes one address may type in a quarter of an hour, TRIES in online.py
SPELLINGS = ("X-Forwarded-For", "X-Real-IP", "X-Client-IP", "True-Client-IP", "CF-Connecting-IP", "X_Forwarded_For")  # where proxies put an address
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

    def sign_in(self, body: bytes, more: str = "") -> bytes:
        return (f"POST /v1/demo/sign-in HTTP/1.1\r\n{self.common}{more}Origin: {self.origin}\r\n"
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


def wrong_passcode(site: Site, more: str = "") -> str:
    """The service's own word for what became of one wrong passcode, sent with `more` headers."""
    body = json.dumps({"passcode": "proxy check, not a passcode"}).encode()
    try:
        with site.open(20, slow=False) as s:
            s.sendall(site.sign_in(body, more) + body)
            status, reply, _ = answer(s)
    except OSError:
        return "got no answer"
    return next((x for x in ("wrong_passcode", "too_many_tries", "unavailable") if f'"{x}"'.encode() in reply), f"was answered {status}")


def invented(site: Site, ip_header: str) -> str:
    """'' when an address that a visitor writes into the headers changes nothing, otherwise what happened. Each try claims a new
    address, IPv4 and IPv6 in turn, so "too many tries" can only come when the service counts by something else: the connection."""
    if not re.fullmatch(r"[A-Za-z0-9-]+", ip_header):
        raise ValueError("--ip-header must be one header name, the one in DEMO_IP_HEADER")
    names = dict.fromkeys((ip_header, *SPELLINGS))
    a, b = random.randrange(256), random.randrange(0xffff)
    for n in range(TRIES + 1):
        ip = f"2001:db8:{(b + n) % 0x10000:x}::1" if n % 2 else f"198.{18 + n % 4 // 2}.{a}.{n + 1}"  # two ranges kept free for tests
        word = wrong_passcode(site, "".join(f"{x}: {ip}\r\n" for x in names) + (f'Forwarded: for="[{ip}]"\r\n' if n % 2 else f"Forwarded: for={ip}\r\n"))
        if word == "too_many_tries":
            return ""
        if word == "unavailable":
            return f"the service can't read the visitor's address in {ip_header}: look at DEMO_IP_HEADER and at what the proxy writes there"
        if word != "wrong_passcode":
            return f"a wrong passcode {word}, too little to tell"
    return "a visitor can invent an address, so every limit per address is gone"


def on_enter(words: str) -> None:
    input(f"\n{words} Then press Enter. ")


def two_networks(site: Site, change) -> str:
    """'' when a second network is counted by itself, otherwise what happened. Right after `invented`, which leaves this network refused.
    `change(words)` lets the person change the network and returns when that is done."""
    def word_after(words: str) -> str:
        for ask in (words, *["The demo does not answer yet. Look at the connection."] * 5):
            change(ask)
            if (word := wrong_passcode(site)) != "got no answer":
                break
        return word
    word = word_after("Now connect this computer to a second network: a phone without Wi-Fi that shares its connection.")
    if word == "too_many_tries":
        return "the service sees one address for both, so all judges would share one limit. Or this computer was still on the first network"
    if word != "wrong_passcode":
        return f"on the second network a wrong passcode {word}, too little to tell"
    word = word_after("Now go back to the first network.")
    return "" if word == "too_many_tries" else ("can't tell: the first network is not refused any more, so the second one proved nothing. The service was "
                                                "restarted, a quarter of an hour went by, or this is another network. Run the whole check again")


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


def stays_up(site: Site, first: bytes, visitors: int, hold: float = 0) -> str:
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
        until = time.monotonic() + (hold or HOLD)
        while time.monotonic() < until:
            ok, status = healthy(site)
            if not ok:
                return f"/healthz answered {status}" if status else f"/healthz gave no answer within {QUICK:g} seconds"
            time.sleep(0.5)
        return ""
    finally:
        for s in held:
            s.close()


def check(url: str, ip_header: str, say=print, change=None) -> bool:
    """`change` as in `two_networks`; without it that part is left out, and the result says so."""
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
    problem = invented(site, ip_header)
    counted = not problem
    good = good and counted
    say(f"{'FAIL' if problem else 'pass'}  an invented address in {ip_header} and {len({*SPELLINGS} - {ip_header}) + 1} usual headers: {problem or 'changes nothing'}")
    for name, first in (("unfinished headers", f"GET /healthz HTTP/1.1\r\n{site.common}X-Slow: ".encode()),
                        ("unfinished bodies", site.sign_in(b"x" * 900) + b"x"),
                        ("unread replies", f"GET {path} HTTP/1.1\r\n{site.common}\r\n".encode())):
        problem = stays_up(site, first, VISITORS)
        good = good and not problem
        say(f"{'FAIL' if problem else 'pass'}  {VISITORS} {name} at once: {problem or '/healthz stayed quick, whether the proxy let them wait or refused some'}")
    if counted and change:  # also after another failure: it may be the proxy's cap on this computer's connections (README)
        problem = two_networks(site, change)
        good = good and not problem
        say(f"{'FAIL' if problem else 'pass'}  two networks: {problem or 'each is counted by itself'}")
    holds = f"This holds only when the `started` line in the service's log says \"ip_header\": \"{ip_header}\"."
    if not good:
        say("FAIL: do not open the demo at this address.")
    elif change:
        say(f"PASS: the proxy waits for slow requests, nobody can invent an address, and two networks count apart. {holds} "
            "Now check response buffering, the connection cap and the container's own address by hand (README).")
    else:
        say(f"ONE NETWORK ONLY, good so far. {holds} Not shown: that two networks count apart. If they do not, all judges count as one "
            "address and share one limit. Do not open the demo before the check without --one-network says so.")
    return good


def main(words=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", help="the demo's public address, the same as DEMO_ORIGIN")
    ap.add_argument("--ip-header", help="the header named in DEMO_IP_HEADER; the `started` line in the service's log shows it")
    ap.add_argument("--one-network", action="store_true", help="leave out the second network; the result then says what is not shown")
    ap.add_argument("--watch", action="store_true", help="only watch /healthz for five minutes, from a second network")
    args = ap.parse_args(words)
    try:
        if args.watch:
            trouble = stays_up(Site(args.url), b"", 0, 300)
            print(f"FAIL: {trouble}" if trouble else "PASS: /healthz stayed quick")
            return 1 if trouble else 0
        if not args.ip_header:
            ap.error("say with --ip-header which header the service reads (DEMO_IP_HEADER; `ip_header` in the `started` line of its log). "
                     "Without it nobody can tell whether a visitor can invent an address")
        if not args.one_network and not sys.stdin.isatty():
            ap.error("run it in a terminal: it asks you to change the network. Without that part: --one-network")
        return 0 if check(args.url, args.ip_header, change=None if args.one_network else on_enter) else 1
    except EOFError:
        print("\nFAIL: stopped before the second network was tried.")
        return 1
    except ValueError as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
