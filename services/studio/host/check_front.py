"""Checks the front door of the judges' demo from outside (WEB-062, ADR-0141 item 8), beside check_proxy.py, which checks slow visitors:

    python3 services/studio/host/check_front.py https://demo.example.com

Only the demo's own name gets an answer, and only over https. The service has no way in of its own. A request that is too large or broken is refused, on
the demo's own page. A visitor cannot pretend to come from another address, also with a list of them or two headers. One address holds at most 240
connections, with 200 requests under way. It types 13 wrong passcodes, so nobody on this network may mistype one for 15 minutes afterwards; the right
passcode still works. A restart of the demo clears the count.
Standard library only; it changes nothing."""
from __future__ import annotations

import re
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

ONCE = ("strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options")  # the service sends them, the front door adds none
MOST_BYTES = 300 * 1024  # client_max_body_size in nginx.conf
MOST_LINES, TRIED = 240, 300  # connections of one address: allowed by demo-firewall, and opened here
MOST_AT_ONCE, BEGUN = 200, 230  # requests of one address under way: allowed by nginx.conf, and begun here
WRONG = b'{"passcode": "a wrong one, on purpose"}'
INVENTED = ("x-forwarded-for: 198.51.100.77, 198.51.100.78", "X-Forwarded-For: 198.51.100.77\r\nX-Forwarded-For: 198.51.100.78")  # check_proxy.py tries one address at a time


class Front:
    def __init__(self, url: str, source: str = ""):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.port or u.path.strip("/") or u.query:
            raise ValueError("give the address judges open, for example https://demo.example.com")
        self.host, self.source = u.hostname, (source, 0) if source else None

    def line(self, port: int, timeout: float = 20):
        return socket.create_connection((self.host, port), timeout, self.source)

    def ask(self, first: str = "GET /healthz", more: str = "", body: bytes = b"", host: str = "", called: str = "", port: int = 443, plain: bool = False) -> tuple:
        """(status, headers in small letters, body) of one request; status 0 when no answer came. `called`: the name in the TLS handshake.
        `plain`: http, also on the port for https."""
        said = f"{first} HTTP/1.1\r\nHost: {host or self.host}\r\nConnection: close\r\n{more}\r\n".encode() + body
        raw = b""
        try:
            with self.line(port) as s:
                if port == 443 and not plain:
                    trust = ssl.create_default_context()
                    if called:  # not our name: nobody has a certificate for it, and only the server may be the one that refuses
                        trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE
                    s = trust.wrap_socket(s, server_hostname=called or self.host)
                with s:
                    s.sendall(said)
                    while part := s.recv(65536):
                        raw += part
        except ssl.SSLCertVerificationError:  # told as it is, and the check ends
            raise
        except OSError:
            pass  # refused or cut off: judged by what arrived
        head, _, rest = raw.partition(b"\r\n\r\n")
        status = re.match(rb"HTTP/1\.[01] (\d{3})", head)
        return int(status[1]) if status else 0, [x.partition(":")[::2] for x in head.decode("latin-1").lower().split("\r\n")[1:]], rest

    def try_passcode(self, more: str = "") -> int:
        return self.ask("POST /v1/demo/sign-in", f"Origin: https://{self.host}\r\nContent-Type: application/json\r\nContent-Length: {len(WRONG)}\r\n"
                        + (more + "\r\n" if more else ""), WRONG)[0]

    def hold(self, count: int) -> list:
        """As many of `count` connections as the server takes, still open."""
        def one(_):
            try:
                return self.line(443, 5)
            except OSError:
                return None
        with ThreadPoolExecutor(50) as pool:
            return [s for s in pool.map(one, range(count)) if s]

    def begin(self, count: int) -> tuple:
        """(how many of `count` requests are under way, how many were refused at once). Each says that 900 bytes will come and sends one."""
        def one(_):
            try:
                s = ssl.create_default_context().wrap_socket(self.line(443), server_hostname=self.host)
                s.sendall(f"POST /v1/demo/sign-in HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: 900\r\n\r\nx".encode())
                return s
            except OSError:
                return None
        with ThreadPoolExecutor(50) as pool:
            lines = [s for s in pool.map(one, range(count)) if s]
        time.sleep(2)
        waiting = refused = 0
        for s in lines:
            s.settimeout(0.02)
            try:
                refused += b" 429 " in s.recv(200)
            except socket.timeout:  # no answer yet: it waits for the rest
                waiting += 1
            except OSError:
                pass
            s.close()
        return waiting, refused


def door(front: Front):
    """(what is checked, whether it holds, what was seen) for each check."""
    status, _, body = front.ask()
    yield "the demo answers over https", status == 200 and b'"ok": true' in body, status
    status, headers, _ = front.ask("GET /demo/")
    counts = [sum(name == x for name, _ in headers) for x in ONCE]
    yield "the sign-in page opens, and each of its four protecting headers comes once", status == 200 and counts == [1] * 4, f"{status}, {counts}"
    status, headers, _ = front.ask("GET /demo/?a=1", port=80)
    where = [value.strip() for name, value in headers if name == "location"]
    yield "http is sent on to https", status == 301 and where == [f"https://{front.host}/demo/?a=1"], f"{status} {where}"
    called = [value.strip() for name, value in headers if name == "server"]
    yield "the front door does not say which version it is", called == ["nginx"], called
    seen = [front.ask(called="other.example")[0], front.ask(host="other.example")[0], front.ask(host="other.example", port=80)[0]]
    yield "another name gets no answer: in the handshake, behind our own handshake, over http", seen == [0, 0, 0], seen
    try:
        front.line(8080, 5).close()
        shut = False
    except OSError:
        shut = True
    yield "the service has no way in of its own (port 8080)", shut, "closed" if shut else "OPEN"


def refuse(front: Front):
    said = [front.ask("POST /v1/demo/sign-in", f"Content-Length: {MOST_BYTES + 1}\r\n"), front.ask("POST /demo/", "Content-Length: 1025\r\n"),
            front.ask("GET /demo/", host="no/name"),  # over a handshake with the right name
            front.ask("GET"), front.ask("GET /" + "a" * 10_000), front.ask("TRACE /demo/"), front.ask("GET /demo/", "Transfer-Encoding: unknown\r\n"),
            front.ask("GET /demo/ HTTP/2.0"), front.ask("GET /refused"), front.ask("GET /demo/", plain=True)]
    seen = [status for status, _, _ in said]
    yield ("a request that is too large is refused, one to the pages already above 1 KB, and so is one that is broken, too long, of an unknown kind, or http "
           "on the port for https"), seen == [413, 413, 400, 400, 414, 405, 501, 505, 404, 400], seen
    own = [b'<p lang="en">The demo cannot take this request.' in body and b'<p lang="ar" dir="rtl">' in body and b"nginx" not in body.lower() for _, _, body in said]
    yield "and each time the demo's own page says so, in both languages", all(own), own


def pretend(front: Front):
    seen = [front.try_passcode() for _ in range(11)]
    yield "wrong passcodes of one address are counted, the eleventh has to wait", seen[-1] == 429 and set(seen) <= {403, 429}, seen
    seen = [front.try_passcode(more) for more in INVENTED]
    yield "an invented address changes nothing", seen == [429] * len(INVENTED), seen


def share(front: Front):
    held = front.hold(TRIED)
    for s in held:
        s.close()
    yield f"one address holds at most {MOST_LINES} connections", MOST_LINES - 60 <= len(held) <= MOST_LINES, f"{len(held)} of {TRIED}"
    time.sleep(2)  # until the server knows that these are gone
    waiting, refused = front.begin(BEGUN)
    yield f"and has at most {MOST_AT_ONCE} requests under way", MOST_AT_ONCE - 20 <= waiting <= MOST_AT_ONCE and refused, f"{waiting} of {BEGUN}, {refused} refused"


def tell(checks, say=print) -> bool:
    good = True
    for name, holds, seen in checks:
        good = good and bool(holds)
        say(f"{'pass' if holds else 'FAIL'}  {name}: {seen}")
    return good


def check(url: str, say=print, parts=(door, refuse, pretend, share)) -> bool:
    front = Front(url)
    good = all([tell(part(front), say) for part in parts])  # all of them run, also after a failure
    say("PASS" if good else "FAIL: do not open the demo at this address.")
    return good


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("say it like this: python3 services/studio/host/check_front.py https://demo.example.com")
    try:
        sys.exit(0 if check(sys.argv[1]) else 1)
    except ValueError as exc:
        sys.exit(str(exc))
